"""The outbox: outbound messages as durable rows.

A run never talks to a channel directly. It queues replies; the worker
writes them here when the run ends; a dispatcher (harness/dispatcher.py)
delivers them. Because each message is a row with a status, a crash between
"the run decided to say this" and "the user saw it" loses nothing.
"""
from __future__ import annotations

import sqlite3

from harness.db import now, row_to_dict


def enqueue(conn: sqlite3.Connection, channel: str, conversation: str, body: str,
            event_id: int | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO outbox (event_id, channel, conversation, body, status, created_at) "
        "VALUES (?, ?, ?, ?, 'pending', ?)",
        (event_id, channel, conversation, body, now()),
    )
    return cur.lastrowid


def for_conversation(conn: sqlite3.Connection, conversation: str, after_id: int = 0,
                     statuses: tuple[str, ...] = ("delivered",)) -> list[dict]:
    marks = ",".join("?" for _ in statuses)
    rows = conn.execute(
        f"SELECT * FROM outbox WHERE conversation = ? AND id > ? AND status IN ({marks}) ORDER BY id",
        (conversation, after_id, *statuses),
    ).fetchall()
    return [row_to_dict(r) for r in rows]


def mark(conn: sqlite3.Connection, outbox_id: int, status: str, error: str | None = None) -> None:
    sent = now() if status == "delivered" else None
    conn.execute(
        "UPDATE outbox SET status = ?, sent_at = COALESCE(?, sent_at), error = ? WHERE id = ?",
        (status, sent, error, outbox_id),
    )


def list_outbox(conn: sqlite3.Connection, limit: int = 50) -> list[dict]:
    rows = conn.execute("SELECT * FROM outbox ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [row_to_dict(r) for r in rows]
