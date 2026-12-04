"""The dispatcher: delivers outbox rows to the channel they belong to.

It mirrors the worker on the outbound side. One row at a time it claims a
'pending' message (pending -> sending, atomically), hands it to that
channel's adapter, and marks it 'delivered'. If the adapter raises, the row
goes back to 'pending' with attempts + 1 and the error recorded, and after
MAX_ATTEMPTS it is parked as 'failed'. A row left in 'sending' by a crashed
dispatcher is put back to 'pending' on the next start, so a message is never
lost between "the run decided to say it" and "the channel showed it".

Pacing: at most one delivery per conversation every PACE_SECONDS, so a burst
of replies (a run that sends five messages, or several timers firing at
once) arrives as a readable sequence instead of a flood.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Protocol

from harness import config, db

MAX_ATTEMPTS = 5
PACE_SECONDS = 0.8
POLL_SECONDS = 0.1


class Channel(Protocol):
    def deliver(self, message: dict) -> None: ...


class PollingChannel:
    """Web and console clients poll for 'delivered' rows of their conversation,
    so delivering means making the row visible to them. Kept as an object so
    tests can swap in a channel that fails."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.delivered: list[int] = []

    def deliver(self, message: dict) -> None:
        self.delivered.append(message["id"])


def claim_next(conn, ready_after: dict[str, float]) -> dict | None:
    """Atomically take the oldest pending row whose conversation is not being paced."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        hold = config.SLOW_OUTBOX if config.DEMO_SLOW else 0.0    # recording pace: let "pending" be seen
        rows = conn.execute("SELECT id, conversation FROM outbox WHERE status = 'pending' AND created_at <= ? "
                            "ORDER BY id", (time.time() - hold,)).fetchall()
        t = time.time()
        pick = next((r["id"] for r in rows if ready_after.get(r["conversation"], 0) <= t), None)
        row = None
        if pick is not None:
            row = conn.execute(
                "UPDATE outbox SET status = 'sending', attempts = attempts + 1 "
                "WHERE id = ? AND status = 'pending' RETURNING *", (pick,)
            ).fetchone()
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return db.row_to_dict(row)


def recover(conn) -> int:
    """Rows a crashed dispatcher left in 'sending' go back to 'pending'."""
    return conn.execute("UPDATE outbox SET status = 'pending' WHERE status = 'sending'").rowcount


class Dispatcher:
    def __init__(self, channels: dict[str, Channel] | None = None, db_path: Path | None = None,
                 pace: float = PACE_SECONDS, poll: float = POLL_SECONDS) -> None:
        self.channels = channels or {"web": PollingChannel("web"), "console": PollingChannel("console")}
        self.db_path = db_path
        self.pace = pace
        self.poll = poll
        self.ready_after: dict[str, float] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> "Dispatcher":
        self._thread = threading.Thread(target=self.loop, name="dispatcher", daemon=True)
        self._thread.start()
        return self

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)

    def loop(self) -> None:
        conn = db.connect(self.db_path)
        try:
            recover(conn)
            while not self._stop.is_set():
                if not self.tick(conn):
                    self._stop.wait(self.poll)
        finally:
            conn.close()

    def tick(self, conn) -> bool:
        msg = claim_next(conn, self.ready_after)
        if msg is None:
            return False
        channel = self.channels.get(msg["channel"])
        try:
            if channel is None:
                raise RuntimeError(f"no channel named {msg['channel']!r}")
            channel.deliver(msg)
        except Exception as exc:
            status = "failed" if msg["attempts"] >= MAX_ATTEMPTS else "pending"
            conn.execute("UPDATE outbox SET status = ?, error = ? WHERE id = ?",
                         (status, f"{type(exc).__name__}: {exc}", msg["id"]))
            return True
        conn.execute("UPDATE outbox SET status = 'delivered', sent_at = ?, error = NULL WHERE id = ?",
                     (db.now(), msg["id"]))
        self.ready_after[msg["conversation"]] = time.time() + self.pace
        return True
