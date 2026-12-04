"""The worker: the only thing that starts runs.

Loop: hold the inbox lease -> claim one event -> run it -> commit. One event
at a time, and only while this worker holds the lease, so a second worker
started by mistake sits idle instead of racing the first (the guide's
"single active worker per inbox").

A run:
  * loads a snapshot of agent/memory/ into the context;
  * calls tools only through the permission-checked gateway;
  * either finishes, or parks on an ask-tier call (Deferred). A parked run
    saves its resume state on the `runs` row; the approval event that the
    Approve/Deny click writes into the inbox later resumes it here.

Commit is where split-brain is stopped. Inside one BEGIN IMMEDIATE
transaction the worker re-checks that it still holds the lease and still
owns the event. If a second worker took over while this one was slow, the
check fails, the transaction rolls back, and this worker's replies and
memory writes are discarded. While the transaction holds the write lock,
nobody can take the lease, so the check stays true until COMMIT.
"""
from __future__ import annotations

import json
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Callable

from harness import approvals, config, db, inbox, outbox
from harness.memory import MemoryStore
from harness.tools import Deferred, LeaseLost, ToolGateway
from runners.base import RunContext, RunResult, Runner


class Worker:
    def __init__(self, runner: Runner, db_path: Path | None = None, worker_id: str | None = None,
                 sessions_dir: Path | None = None, memory_dir: Path | None = None,
                 poll: float = config.WORKER_POLL_SECONDS, lease_ttl: float = config.LEASE_SECONDS,
                 on_audit: Callable[[dict], None] | None = None) -> None:
        self.runner = runner
        self.db_path = db_path
        self.worker_id = worker_id or f"worker-{uuid.uuid4().hex[:6]}"
        self.sessions_dir = Path(sessions_dir or config.SESSIONS_DIR)
        self.memory = MemoryStore(Path(memory_dir or config.MEMORY_DIR))
        self.memory.ensure()
        self.poll = poll
        self.lease_ttl = lease_ttl
        self.on_audit = on_audit
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.holding = False
        self.processed: list[int] = []            # event ids this worker committed
        self.discarded: list[int] = []            # event ids whose result was rejected at commit

    # ------------------------------------------------------------ control
    def start(self) -> "Worker":
        self._thread = threading.Thread(target=self.loop, name=self.worker_id, daemon=True)
        self._thread.start()
        return self

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)

    # --------------------------------------------------------------- loop
    def loop(self) -> None:
        conn = db.connect(self.db_path)
        try:
            while not self._stop.is_set():
                try:
                    worked = self.tick(conn)
                except Exception:                    # never let one bad event kill the loop
                    traceback.print_exc()
                    worked = False
                if not worked:
                    self._stop.wait(self.poll)
        finally:
            if self.holding:
                inbox.release_lease(conn, self.worker_id)
            conn.close()

    def tick(self, conn) -> bool:
        had = self.holding
        self.holding = inbox.acquire_lease(conn, self.worker_id, ttl=self.lease_ttl)
        if not self.holding:
            return False
        if not had:
            inbox.requeue_stale(conn, self.worker_id)
        event = inbox.claim_next(conn, self.worker_id, min_age=config.SLOW_PENDING if config.DEMO_SLOW else 0.0)
        if event is None:
            return False
        self.process(conn, event)
        return True

    # -------------------------------------------------------------- a run
    def process(self, conn, event: dict) -> None:
        if config.DEMO_SLOW:                         # recording pace: let "claimed" be seen
            time.sleep(config.SLOW_CLAIMED)
        if event["source"] == "approval":
            return self._resume(conn, event)
        run_id = conn.execute(
            "INSERT INTO runs (event_id, runner, status, started_at) VALUES (?, ?, 'running', ?)",
            (event["id"], self.runner.name, db.now())).lastrowid
        ctx = self._context(conn, event, event, run_id)
        self._execute(conn, event, ctx, lambda: self.runner.run(ctx), reply_event=event)

    def _resume(self, conn, approval_event: dict) -> None:
        p = approval_event["payload"]
        run = db.row_to_dict(conn.execute("SELECT * FROM runs WHERE id = ?", (p["run_id"],)).fetchone())
        if run is None or run["status"] != "waiting":
            inbox.complete(conn, approval_event["id"], "done", error="no waiting run to resume")
            return
        origin = db.row_to_dict(conn.execute("SELECT * FROM events WHERE id = ?", (run["event_id"],)).fetchone())
        ctx = self._context(conn, approval_event, origin, run["id"])
        ctx.log("resume", approval_id=p["approval_id"], decision=p["decision"])
        state = run["state"] or {}
        self._execute(conn, approval_event, ctx,
                      lambda: self.runner.resume(ctx, state, p["decision"]), reply_event=origin,
                      finish_events=[origin["id"]])

    def _context(self, conn, claimed: dict, origin: dict, run_id: int) -> RunContext:
        gateway = ToolGateway(conn, origin, run_id, self.worker_id, self.memory,
                              audit=self.on_audit, lease_ttl=self.lease_ttl, claim_id=claimed["id"])
        ctx = RunContext(event=origin, run_id=run_id, tool_handler=gateway)
        ctx.memory = self.memory.snapshot()
        ctx.gateway = gateway
        return ctx

    def _execute(self, conn, claimed: dict, ctx: RunContext, call: Callable[[], RunResult],
                 reply_event: dict, finish_events: list[int] | None = None) -> None:
        state = None
        try:
            result = call() or RunResult()
        except Deferred as d:
            ctx.log("deferred", approval_id=d.approval_id, tool=d.tool, args=d.call_args, rule=d.verdict.rule)
            ctx.send(f"I need your approval before I run {d.tool} (approval #{d.approval_id}, "
                     f"rule {d.verdict.rule}). It's waiting in the approvals panel.")
            state = {**(ctx.resume_hint or {}), "approval_id": d.approval_id, "tool": d.tool, "args": d.call_args}
            result = RunResult(status="waiting", state=state)
        except LeaseLost as exc:
            ctx.log("discarded", reason=str(exc))
            self._discard(conn, claimed, ctx, str(exc))
            return
        except Exception as exc:
            ctx.log("error", error=f"{type(exc).__name__}: {exc}")
            self._write_session(ctx)
            conn.execute("UPDATE runs SET status = 'failed', finished_at = ? WHERE id = ?", (db.now(), ctx.run_id))
            inbox.complete(conn, claimed["id"], "failed", error=traceback.format_exc(limit=3))
            self.processed.append(claimed["id"])
            return
        self._commit(conn, claimed, ctx, result, reply_event, finish_events or [])

    def _commit(self, conn, claimed: dict, ctx: RunContext, result: RunResult, reply_event: dict,
                finish_events: list[int]) -> None:
        conn.execute("BEGIN IMMEDIATE")
        try:
            if not inbox.owns(conn, self.worker_id, claimed["id"]):
                conn.execute("ROLLBACK")
                ctx.log("discarded", reason="lease or claim lost before commit; result rejected")
                self._discard(conn, claimed, ctx, "lease lost before commit")
                return
            for path, content, mode in ctx.memory_writes:          # written back at the end of the run
                ctx.call_tool("memory_write", {"path": path, "content": content, "mode": mode})
            payload = reply_event.get("payload") or {}
            for text in ctx.replies:
                outbox.enqueue(conn, payload.get("channel", "web"), payload.get("conversation", "web"),
                               text, event_id=claimed["id"])
            conn.execute("UPDATE runs SET status = ?, state = ?, finished_at = ? WHERE id = ?",
                         (result.status, db.dumps(result.state) if result.state else None, db.now(), ctx.run_id))
            if result.status == "waiting":
                inbox.complete(conn, claimed["id"], "waiting")
            else:
                inbox.complete(conn, claimed["id"], "done")
                for eid in finish_events:                           # the parked event is finished too
                    inbox.complete(conn, eid, "done")
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        self._write_session(ctx)
        self.processed.append(claimed["id"])

    def _discard(self, conn, claimed: dict, ctx: RunContext, why: str) -> None:
        """The loser of a split-brain keeps nothing: no outbox rows, no memory, no status change."""
        self._write_session(ctx)
        conn.execute("UPDATE runs SET status = 'discarded', finished_at = ? WHERE id = ?", (db.now(), ctx.run_id))
        self.discarded.append(claimed["id"])

    def _write_session(self, ctx: RunContext) -> None:
        """One JSONL file per run, appended as it is written (the stage 10 idea)."""
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        with open(self.sessions_dir / f"run_{ctx.run_id:05d}.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"kind": "event", "worker": self.worker_id, "event": ctx.event}, default=str) + "\n")
            for step in ctx.transcript:
                f.write(json.dumps(step, default=str, ensure_ascii=False) + "\n")
        ctx.transcript.clear()


def wait_for(predicate: Callable[[], bool], timeout: float = 5.0, interval: float = 0.05) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()
