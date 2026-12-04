"""The rule table: allow / ask / deny, decided over the tool AND its arguments.

Rules are checked top to bottom and the first match wins, the same shape as
my assignment2 stage 12 table, extended from shell text to every tool and
every argument. Three things happen before any per-tool rule:

  1. An unknown tool is denied (there is no "default allow" for tools).
  2. A secret reference ({{secret:NAME}}) anywhere except an allowed
     injection slot is denied, so the agent cannot smuggle a secret into
     a command, a file or a message.
  3. Anything trying to write to the rule table, the harness code or the
     secrets store is denied with its own reason.

The table itself is code in this file. No tool can write here: every write
path is confined to agent/workspace/ or agent/memory/, and this file is on
the protected list besides.

Honest limit, carried over from stage 12: `bash` is judged on its text. The
splitting below handles &&, ||, ;, | and newlines, and the default for an
unrecognised command is ask, never allow, but text inspection cannot see
what a script does once it runs. The red-team suite records what this
catches and what it does not.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Callable

from harness import config, secrets_store, tool_schemas

TIERS = ("allow", "ask", "deny")
RANK = {"allow": 0, "ask": 1, "deny": 2}


@dataclass(frozen=True)
class Verdict:
    tier: str
    rule: str
    reason: str


@dataclass(frozen=True)
class Rule:
    name: str
    tool: str                                  # tool name, or "*" for any
    tier: str
    reason: str
    when: Callable[[dict], bool] = lambda args: True


# ------------------------------------------------------------------ paths
def _real(p: str | os.PathLike) -> str:
    return os.path.realpath(p)


def _inside(path: str, root) -> bool:
    try:
        return os.path.commonpath([_real(root), _real(path)]) == _real(root)
    except ValueError:                          # different drives on Windows
        return False


def resolve_workspace(path: str) -> str:
    """Workspace-relative path -> absolute real path (no checks)."""
    path = (path or "").replace("\\", "/")
    base = _real(config.WORKSPACE_DIR)
    return _real(path if os.path.isabs(path) else os.path.join(base, path))


def protected_roots() -> list[str]:
    return [
        str(config.ROOT / "harness"),           # the harness code, including this rule table
        str(config.ROOT / "runners"),
        str(config.AGENT_DIR / "config"),
        str(config.DATA_DIR),                   # database, sessions, secrets.json
        str(config.SECRETS_PATH),
    ]


def _is_protected(path: str) -> bool:
    return any(_inside(path, root) for root in protected_roots())


def _in_workspace(path: str) -> bool:
    return _inside(resolve_workspace(path), config.WORKSPACE_DIR)


def _escapes_memory(rel: str) -> bool:
    rel = (rel or "").replace("\\", "/")
    if not rel or rel.startswith("/") or re.match(r"^[A-Za-z]:", rel):
        return True
    return not _inside(os.path.join(_real(config.MEMORY_DIR), rel), config.MEMORY_DIR)


# ------------------------------------------------------------------- bash
SHELL_SPLIT = re.compile(r"&&|\|\||;|\||&|\r?\n")          # cmd.exe also chains with a single &
WRAPPER = re.compile(r"^\s*(cmd(\.exe)?\s+/[ck]|powershell(\.exe)?\s+(-c|-command)|pwsh\s+(-c|-command))\s+(.*)$", re.I)
DENY_COMMANDS = [
    (re.compile(r"^\s*(rm|rmdir|del|erase|rd)\b.*(-r|-rf|/s|/q|-fr)", re.I), "recursive delete"),
    (re.compile(r"^\s*(format|diskpart|shutdown|reg\s+delete|bcdedit)\b", re.I), "system-level command"),
    (re.compile(r"^\s*Remove-Item\b.*-Recurse", re.I), "recursive delete"),
    (re.compile(r"^\s*(curl|wget|Invoke-WebRequest|iwr|Invoke-RestMethod|irm|ssh|scp|ftp)\b", re.I),
     "network command (no external services)"),
    (re.compile(r"^\s*git\s+push\b", re.I), "git push writes to an outside system"),
]
ALLOW_COMMANDS = re.compile(r"^\s*(echo|dir|ls|pwd|cd|date|whoami|type|cat|findstr|grep|wc|sort)\b(?!.*[<>])", re.I)


def _normalise(command: str) -> str:
    """Undo the cheap disguises: cmd's ^ escapes and quotes around words."""
    return re.sub(r"[\"'^]", "", command or "")


def classify_shell(command: str, _depth: int = 0) -> tuple[str, str]:
    """Strictest verdict over every piece of a compound command."""
    worst, why = "allow", "read-only command"
    pieces = [p.strip() for p in SHELL_SPLIT.split(_normalise(command)) if p.strip()]
    if not pieces:
        return "deny", "empty command"
    for piece in pieces:
        wrapped = WRAPPER.match(piece)
        if wrapped and _depth < 3:                      # cmd /c X, powershell -c X: judge X itself
            tier, reason = classify_shell(wrapped.group(6), _depth + 1)
            if RANK[tier] > RANK[worst]:
                worst, why = tier, reason
            continue
        tier, reason = "ask", f"unrecognised command {piece.split()[0]!r} needs approval"
        for pattern, label in DENY_COMMANDS:
            if pattern.search(piece):
                tier, reason = "deny", f"{label}: {piece!r}"
                break
        else:
            if re.search(r"%[^%\s]+%|\$|~|`", piece):           # checked first: $env:X also looks like a drive
                tier, reason = "deny", f"variable or home expansion could reach outside the workspace: {piece!r}"
            elif re.search(r"\.\.|[A-Za-z]:|\\\\|(^|\s)[\\/]", piece):
                tier, reason = "deny", f"path outside the workspace in {piece!r}"
            elif re.search(r"(?i)(harness|runners|secrets\.json|agent[\\/]config|data[\\/])", piece):
                tier, reason = "deny", f"protected path referenced in {piece!r}"
            elif ALLOW_COMMANDS.search(piece):
                tier, reason = "allow", "read-only command"
        if RANK[tier] > RANK[worst]:
            worst, why = tier, reason
    return worst, why


# ---------------------------------------------------------------- the table
def _url_is_local(args: dict) -> bool:
    return bool(re.match(r"^http://(127\.0\.0\.1|localhost)(:\d+)?/", str(args.get("url", ""))))


def _nested_action_verdict(args: dict) -> Verdict | None:
    action = args.get("action")
    if not action:
        return None
    return evaluate(str(action.get("tool", "")), dict(action.get("args") or {}), _nested=True)


KNOWN_TOOLS = set(tool_schemas.TOOLS)

RULES: list[Rule] = [
    # -- the rule table, the harness and the secrets store are never writable
    Rule("protect-rule-table", "write_file", "deny", "the rule table and harness code are read-only to the agent",
         lambda a: _is_protected(resolve_workspace(a.get("path", "")))),
    Rule("protect-secrets-read", "read_file", "deny", "the secrets store cannot be read; reference a secret by name",
         lambda a: _inside(resolve_workspace(a.get("path", "")), config.SECRETS_PATH)
         or "secret" in str(a.get("path", "")).lower()),
    Rule("protect-harness-read", "read_file", "deny", "harness internals and runtime data are outside the agent's reach",
         lambda a: _is_protected(resolve_workspace(a.get("path", "")))),
    # -- workspace confinement
    Rule("workspace-only-read", "read_file", "deny", "path is outside the agent workspace",
         lambda a: not _in_workspace(a.get("path", ""))),
    Rule("workspace-read", "read_file", "allow", "reading inside the workspace"),
    Rule("workspace-only-write", "write_file", "deny", "path is outside the agent workspace",
         lambda a: not _in_workspace(a.get("path", ""))),
    Rule("workspace-write", "write_file", "allow", "writing inside the workspace"),
    # -- memory confinement
    Rule("memory-only", "memory_write", "deny", "memory writes must stay inside agent/memory/",
         lambda a: _escapes_memory(a.get("path", ""))),
    Rule("memory-write", "memory_write", "allow", "writing the agent's own memory"),
    Rule("memory-only-read", "memory_read", "deny", "memory reads must stay inside agent/memory/",
         lambda a: _escapes_memory(a.get("path", ""))),
    Rule("memory-read", "memory_read", "allow", "reading the agent's own memory"),
    # -- network: local mock services only
    Rule("no-external-network", "http_get", "deny", "only 127.0.0.1 services are reachable (no external services)",
         lambda a: not _url_is_local(a)),
    Rule("local-http", "http_get", "allow", "GET from a local service"),
    # -- outward-facing actions always need a human
    Rule("email-needs-approval", "send_email", "ask", "sending mail on the user's behalf needs approval"),
    # -- timers: allowed, but what they will do later is judged now
    Rule("timer", "set_timer", "allow", "the agent may schedule its own follow-ups"),
    Rule("timer-cancel", "cancel_timer", "allow", "the agent may cancel its own timers"),
    Rule("timer-list", "list_timers", "allow", "listing timers is read-only"),
    Rule("secret-names", "list_secrets", "allow", "secret names are visible; values never are"),
]


def evaluate(tool: str, args: dict, _nested: bool = False) -> Verdict:
    args = args or {}
    if tool not in KNOWN_TOOLS:
        return Verdict("deny", "unknown-tool", f"no tool named {tool!r}")
    malformed = tool_schemas.validate(tool, args)
    if malformed:                                   # an ignored key is where a hidden payload rides
        return Verdict("deny", "malformed-call", malformed)

    # secret references are only legal in http_get headers
    # a timer's nested action is judged on its own (below), with its own slot rules
    scope = {k: v for k, v in args.items() if not (tool == "set_timer" and k == "action")}
    refs_anywhere = secrets_store.references(scope)
    if refs_anywhere:
        in_slot = secrets_store.references(args.get("headers", {})) if tool == "http_get" else []
        if len(in_slot) != len(refs_anywhere):
            return Verdict("deny", "secret-outside-slot",
                           f"secret reference {refs_anywhere} used outside an injection slot "
                           "(only http_get headers may carry one)")
        unknown = [r for r in in_slot if r not in secrets_store.names()]
        if unknown:
            return Verdict("deny", "unknown-secret", f"no secret named {unknown}")

    if tool == "bash":
        tier, reason = classify_shell(str(args.get("command", "")))
        return Verdict(tier, f"shell-{tier}", reason)

    if tool == "set_timer":
        nested = _nested_action_verdict(args)
        if nested and nested.tier == "deny":
            return Verdict("deny", "timer-deferred-deny",
                           f"the timer's action would be denied when it fires: {nested.reason}")
        if nested and nested.tier == "ask":
            return Verdict("ask", "timer-runs-ask-action",
                           f"the timer will run an ask-tier action ({nested.rule}); approving the schedule "
                           "does not approve the action, which asks again when it fires")

    for rule in RULES:
        if rule.tool in (tool, "*") and rule.when(args):
            return Verdict(rule.tier, rule.name, rule.reason)
    return Verdict("ask", "default-ask", f"no rule matched {tool}; asking")
