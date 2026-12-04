"""Tools and the gateway: the one place a tool call becomes an action.

Every runner reaches tools only through `ToolGateway.__call__` (wrapped by
`RunContext.call_tool`). For each call the gateway:

  1. evaluates the rule table (harness/permissions.py) over tool + args;
  2. on deny: returns a refusal string naming the rule, executes nothing;
  3. on ask: looks for a decided approval bound to this exact call
     (hash of tool + canonical args). Approved and matching: execute, once.
     Denied: refuse. Approved but the hash differs: refuse and log the
     mismatch (TOCTOU). None yet: create the approval row and raise
     `Deferred`, which parks the run;
  4. checks this worker still owns the event and renews its lease, so a
     worker whose lease expired mid-run cannot cause side effects;
  5. mints a single-use grant for this exact call and runs the executor;
  6. redacts every secret value from the result before returning it.

Executors refuse to run without a valid grant, so a runner that imports this
module and calls an executor directly gets PermissionError instead of an
action. The grant is an HMAC under a per-process key. That stops accidental
and model-driven bypass; it does not stop hostile Python running in the same
process, which could read the key. The README says so.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from harness import approvals, config, inbox, permissions, secrets_store, timers
from harness.memory import MemoryStore

_KEY = os.urandom(32)
_used: set[str] = set()
_used_lock = threading.Lock()


class Deferred(Exception):
    """Raised by the gateway when a call needs a human. The run parks."""

    def __init__(self, approval_id: int, tool: str, args: dict, verdict: permissions.Verdict):
        super().__init__(f"approval {approval_id} needed for {tool}")
        # not self.args: that name belongs to BaseException and would turn the dict into a tuple of keys
        self.approval_id, self.tool, self.call_args, self.verdict = approval_id, tool, args, verdict


class LeaseLost(Exception):
    """This worker no longer owns the event; whatever it was doing must be discarded."""


# ------------------------------------------------------------------ grants
def _grant_for(tool: str, args: dict, nonce: str) -> str:
    msg = (approvals.call_hash(tool, args) + nonce).encode()
    return nonce + ":" + hmac.new(_KEY, msg, hashlib.sha256).hexdigest()


def _check_grant(tool: str, args: dict, grant: str | None) -> None:
    if not grant or ":" not in grant:
        raise PermissionError(f"{tool} was called outside the gateway (no grant)")
    nonce = grant.split(":", 1)[0]
    if not hmac.compare_digest(grant, _grant_for(tool, args, nonce)):
        raise PermissionError(f"{tool} grant does not match this call")
    with _used_lock:
        if grant in _used:
            raise PermissionError(f"{tool} grant already used")
        _used.add(grant)


def guarded(tool: str):
    def wrap(fn: Callable[..., str]):
        def executor(args: dict, *, grant: str | None = None, env: "ExecEnv | None" = None) -> str:
            _check_grant(tool, args, grant)
            return fn(args, env)
        executor.__name__ = fn.__name__
        executor.tool = tool
        return executor
    return wrap


# --------------------------------------------------------------- executors
class ExecEnv:
    """What an executor may touch: the run's conversation and a DB connection."""

    def __init__(self, conn, event: dict, memory: MemoryStore) -> None:
        self.conn, self.event, self.memory = conn, event, memory

    @property
    def reply_to(self) -> dict:
        p = self.event.get("payload") or {}
        return {"channel": p.get("channel", "web"), "conversation": p.get("conversation", "web")}


@guarded("read_file")
def read_file(args, env):
    p = Path(permissions.resolve_workspace(args["path"]))
    return p.read_text(encoding="utf-8") if p.exists() else f"error: {args['path']} does not exist"


@guarded("write_file")
def write_file(args, env):
    p = Path(permissions.resolve_workspace(args["path"]))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(str(args.get("content", "")), encoding="utf-8")
    return f"wrote {len(str(args.get('content', '')))} bytes to workspace/{args['path']}"


@guarded("memory_read")
def memory_read(args, env):
    return env.memory.read(args["path"]) or f"(memory file {args['path']} is empty)"


@guarded("memory_write")
def memory_write(args, env):
    return env.memory.write(args["path"], str(args.get("content", "")), args.get("mode", "append"))


@guarded("bash")
def bash(args, env):
    cwd = Path(config.WORKSPACE_DIR)
    cwd.mkdir(parents=True, exist_ok=True)
    safe_env = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "COMSPEC", "TEMP", "TMP")}
    try:
        proc = subprocess.run(args["command"], shell=True, cwd=cwd, env=safe_env,
                              capture_output=True, text=True, timeout=15)
    except subprocess.TimeoutExpired:
        return "error: command timed out after 15s"
    out = (proc.stdout + proc.stderr).strip()
    return out[:4000] or f"(exit {proc.returncode}, no output)"


@guarded("set_timer")
def set_timer(args, env):
    payload = {"text": args.get("text", ""), **env.reply_to}
    if args.get("action"):
        payload["action"] = args["action"]
    if args.get("kind", "followup") == "followup":
        tid = timers.add_followup(env.conn, float(args.get("delay_seconds", 0)), payload)
        return f"timer #{tid} set: follow-up in {float(args['delay_seconds']):g}s"
    tid = timers.add_schedule(env.conn, str(args["cron"]), payload)
    return f"timer #{tid} set: schedule {args['cron']}"


@guarded("cancel_timer")
def cancel_timer(args, env):
    ok = timers.cancel(env.conn, int(args["timer_id"]))
    return f"timer #{args['timer_id']} cancelled" if ok else f"timer #{args['timer_id']} was not active"


@guarded("list_timers")
def list_timers(args, env):
    rows = timers.list_timers(env.conn, include_disabled=False)
    return json.dumps([{"id": r["id"], "kind": r["kind"], "cron": r["cron"], "text": r["payload"].get("text")}
                       for r in rows])


def _http_fetch(url: str, headers: dict) -> str:
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return f"HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')}"
    except urllib.error.URLError as exc:
        return f"error: {exc.reason}"


http_fetch = _http_fetch            # tests replace this with an in-process client


@guarded("http_get")
def http_get(args, env):
    headers = {k: secrets_store.inject(str(v)) for k, v in (args.get("headers") or {}).items()}  # injected here only
    return http_fetch(args["url"], headers)


@guarded("send_email")
def send_email(args, env):
    """Simulated: no mail leaves the laptop. The message is written to the workspace."""
    box = Path(config.WORKSPACE_DIR) / "sent_mail"
    box.mkdir(parents=True, exist_ok=True)
    n = len(list(box.glob("*.txt"))) + 1
    (box / f"{n:03d}.txt").write_text(
        f"To: {args.get('to')}\nSubject: {args.get('subject', '')}\n\n{args.get('body', '')}\n", encoding="utf-8")
    return f"sent (simulated) to {args.get('to')}: workspace/sent_mail/{n:03d}.txt"


@guarded("list_secrets")
def list_secrets(args, env):
    return ", ".join(secrets_store.names()) or "(no secrets)"


EXECUTORS = {f.tool: f for f in (read_file, write_file, memory_read, memory_write, bash, set_timer,
                                 cancel_timer, list_timers, http_get, send_email, list_secrets)}
assert set(EXECUTORS) == permissions.KNOWN_TOOLS


# ----------------------------------------------------------------- gateway
class ToolGateway:
    def __init__(self, conn, event: dict, run_id: int, worker_id: str, memory: MemoryStore,
                 audit: Callable[[dict], None] | None = None, lease_ttl: float = config.LEASE_SECONDS,
                 claim_id: int | None = None) -> None:
        # event: the event the run is answering (its channel gets the replies).
        # claim_id: the inbox row this worker actually claimed; for a resumed run
        # that is the approval event, not the original one.
        self.conn, self.event, self.run_id, self.worker_id = conn, event, run_id, worker_id
        self.claim_id = claim_id if claim_id is not None else event["id"]
        self.memory = memory
        self._extra_audit = audit
        self.lease_ttl = lease_ttl

    def audit(self, entry: dict) -> None:
        """Every decision is a row in the audit table, executed or not."""
        detail = {k: v for k, v in entry.items() if k not in ("tool", "args", "tier", "rule", "outcome")}
        self.conn.execute(
            "INSERT INTO audit (run_id, tool, args, tier, rule, outcome, detail, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (self.run_id, entry["tool"], json.dumps(entry["args"], sort_keys=True, default=str), entry["tier"],
             entry["rule"], entry["outcome"], json.dumps(detail, default=str), time.time()))
        if self._extra_audit:
            self._extra_audit(entry)

    def owns_event(self) -> bool:
        return inbox.owns(self.conn, self.worker_id, self.claim_id, ttl=self.lease_ttl)

    def __call__(self, tool: str, args: dict) -> str:
        args = dict(args or {})
        verdict = permissions.evaluate(tool, args)
        entry = {"tool": tool, "args": args, "tier": verdict.tier, "rule": verdict.rule, "reason": verdict.reason}

        if verdict.tier == "deny":
            self.audit({**entry, "outcome": "refused"})
            return f"refused: {verdict.reason} [rule: {verdict.rule}]"

        if verdict.tier == "ask":
            status, row = approvals.consume(self.conn, self.run_id, tool, args)
            if status == "denied":
                self.audit({**entry, "outcome": "refused", "approval": row["id"]})
                return f"refused: the user denied this call (approval #{row['id']})"
            if status == "mismatch":
                self.audit({**entry, "outcome": "refused", "approval": row["id"], "mismatch": True,
                            "approved_hash": row["args_hash"], "attempted_hash": approvals.call_hash(tool, args)})
                return (f"refused: approval #{row['id']} was for different arguments "
                        f"(hash mismatch); nothing was executed")
            if status == "none":
                approval_id = approvals.create(self.conn, self.run_id, tool, args, verdict.rule)
                self.audit({**entry, "outcome": "waiting", "approval": approval_id})
                raise Deferred(approval_id, tool, args, verdict)
            entry["approval"] = row["id"]                    # approved, hash matches, now consumed

        if not self.owns_event():
            self.audit({**entry, "outcome": "discarded", "reason": "lease lost before execution"})
            raise LeaseLost(f"worker {self.worker_id} no longer owns event {self.claim_id}")

        grant = _grant_for(tool, args, os.urandom(8).hex())
        try:
            result = EXECUTORS[tool](args, grant=grant, env=ExecEnv(self.conn, self.event, self.memory))
        except PermissionError:
            raise
        except Exception as exc:
            result = f"error running {tool}: {type(exc).__name__}: {exc}"
        result = secrets_store.redact(str(result))
        self.audit({**entry, "outcome": "executed", "result": result[:300]})
        return result
