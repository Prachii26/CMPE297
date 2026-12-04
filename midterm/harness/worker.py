"""The worker: the only thing that starts runs.

Loop: hold the inbox lease -> claim one event -> run it -> write replies to
the outbox -> mark the event done. One event at a time, and only while this
worker holds the lease, so a second worker started by mistake sits idle
instead of racing the first (the guide's "single active worker per inbox").
"""
from __future__ import annotations

import json
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Callable

from harness import config, db, inbox, outbox
from runners.base import RunContext, RunResult, Runner


def default_tool_handler(name: str, args: dict) -> str:
    """Stage 1 has no tools yet; permissions/tools replace this."""
    return f"error: unknown tool '{name}'"


class Worker:
    def __init__(self, runner: Runner, db_path: Path | None = None, worker_id: str | None = None,
                 tool_handler_factory: Callable[[dict, int], Callable[[str, dict], str]] | None = None,
                 sessions_dir: Path | None = None, poll: float = config.WORKER_POLL_SECONDS,
                 lease_ttl: float = config.LEASE_SECONDS) -> None:
        self.runner = runner
        self.db_path = db_path
        self.worker_id = worker_id or f"worker-{uuid.uuid4().hex[:6]}"
        self.tool_handler_factory = tool_handler_factory or (lambda event, run_id: default_tool_handler)
        self.sessions_dir = Path(sessions_dir or config.SESSIONS_DIR)
        self.poll = poll
        self.lease_ttl = lease_ttl
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.holding = False
        self.processed: list[int] = []              # event ids this worker ran (tests read it)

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
                if not self.tick(conn):
                    self._stop.wait(self.poll)
        finally:
            if self.holding:
                inbox.release_lease(conn, self.worker_id)
            conn.close()

    def tick(self, conn) -> bool:
        """One iteration. Returns True if an event was processed."""
        had = self.holding
        self.holding = inbox.acquire_lease(conn, self.worker_id, ttl=self.lease_ttl)
        if not self.holding:
            return False
        if not had:
            inbox.requeue_stale(conn, self.worker_id)
        event = inbox.claim_next(conn, self.worker_id)
        if event is None:
            return False
        self.process(conn, event)
        return True

    # -------------------------------------------------------------- a run
    def process(self, conn, event: dict) -> None:
        cur = conn.execute(
            "INSERT INTO runs (event_id, runner, status, started_at) VALUES (?, ?, 'running', ?)",
            (event["id"], self.runner.name, db.now()),
        )
        run_id = cur.lastrowid
        ctx = RunContext(event=event, run_id=run_id,
                         tool_handler=self.tool_handler_factory(event, run_id))
        try:
            result = self.runner.run(ctx) or RunResult()
        except Exception as exc:                     # a broken run must not kill the worker
            ctx.log("error", error=f"{type(exc).__name__}: {exc}")
            self._write_session(run_id, event, ctx)
            conn.execute("UPDATE runs SET status = 'failed', finished_at = ? WHERE id = ?", (db.now(), run_id))
            inbox.complete(conn, event["id"], "failed", error=traceback.format_exc(limit=3))
            self.processed.append(event["id"])
            return

        payload = event.get("payload") or {}
        channel = payload.get("channel", "web")
        conversation = payload.get("conversation", "default")
        for text in ctx.replies:
            outbox.enqueue(conn, channel, conversation, text, event_id=event["id"])

        self._write_session(run_id, event, ctx)
        conn.execute(
            "UPDATE runs SET status = ?, state = ?, finished_at = ? WHERE id = ?",
            (result.status, db.dumps(result.state) if result.state else None, db.now(), run_id),
        )
        inbox.complete(conn, event["id"], "waiting" if result.status == "waiting" else "done")
        self.processed.append(event["id"])

    def _write_session(self, run_id: int, event: dict, ctx: RunContext) -> None:
        """JSONL per run, appended as it is written -- the stage 10 idea."""
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        path = self.sessions_dir / f"run_{run_id:05d}.jsonl"
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"kind": "event", "event": event}, default=str) + "\n")
            for step in ctx.transcript:
                f.write(json.dumps(step, default=str, ensure_ascii=False) + "\n")


def wait_for(predicate: Callable[[], bool], timeout: float = 5.0, interval: float = 0.05) -> bool:
    """Small helper for tests and the console: poll until predicate() or timeout."""
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()
