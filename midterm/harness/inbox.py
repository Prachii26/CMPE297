"""The event inbox: a durable table, one writer path, one claimer.

Three guarantees, each enforced in SQL rather than by convention:

1. `add_event` is the only way in. The HTTP handler, the scheduler and the
   approval endpoint all call it, so every run starts from a row here.
2. `claim_next` is atomic. It runs inside BEGIN IMMEDIATE and flips one
   row from 'pending' to 'claimed' with UPDATE ... RETURNING, so two
   claimers can never get the same event, even if both somehow hold the
   lease at once.
3. Only one worker may hold the inbox lease (`acquire_lease`). The guide
   recommends a single active worker per inbox; the lease makes that true
   across processes, and its expiry lets a replacement take over after a
   crash.
"""
from __future__ import annotations

import sqlite3

from harness import config
from harness.db import dumps, now, row_to_dict


def add_event(conn: sqlite3.Connection, source: str, payload: dict, dedupe_key: str | None = None) -> int | None:
    """Write one event. Returns its id, or None if dedupe_key was already seen."""
    try:
        cur = conn.execute(
            "INSERT INTO events (source, payload, status, created_at, dedupe_key) VALUES (?, ?, 'pending', ?, ?)",
            (source, dumps(payload), now(), dedupe_key),
        )
    except sqlite3.IntegrityError:
        return None                       # duplicate delivery of the same source event
    return cur.lastrowid


def claim_next(conn: sqlite3.Connection, worker_id: str, min_age: float = 0.0) -> dict | None:
    """Atomically take the oldest pending event (at least min_age seconds old), or return None."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            """
            UPDATE events
               SET status = 'claimed', claimed_at = ?, worker_id = ?, attempts = attempts + 1
             WHERE id = (SELECT id FROM events WHERE status = 'pending' AND created_at <= ? ORDER BY id LIMIT 1)
               AND status = 'pending'
         RETURNING *
            """,
            (now(), worker_id, now() - min_age),
        ).fetchone()
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return row_to_dict(row)


def complete(conn: sqlite3.Connection, event_id: int, status: str = "done", error: str | None = None) -> None:
    conn.execute(
        "UPDATE events SET status = ?, completed_at = ?, error = ? WHERE id = ?",
        (status, now(), error, event_id),
    )


def requeue_stale(conn: sqlite3.Connection, worker_id: str) -> int:
    """Events left 'claimed' by a worker that is not us go back to pending.

    Called only by the worker that has just taken the lease, so the previous
    holder is known to be gone (its lease expired). The inbox is the source
    of truth: nothing a crashed worker was doing is lost."""
    cur = conn.execute(
        "UPDATE events SET status = 'pending', worker_id = NULL WHERE status = 'claimed' AND worker_id IS NOT ?",
        (worker_id,),
    )
    return cur.rowcount


def acquire_lease(conn: sqlite3.Connection, worker_id: str, name: str = config.INBOX_NAME,
                  ttl: float = config.LEASE_SECONDS) -> bool:
    """Take or renew the single-worker lease on an inbox. True if we hold it."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute("SELECT holder, expires_at FROM leases WHERE name = ?", (name,)).fetchone()
        t = now()
        if row is None:
            conn.execute("INSERT INTO leases (name, holder, expires_at) VALUES (?, ?, ?)", (name, worker_id, t + ttl))
            ok = True
        elif row["holder"] == worker_id or row["expires_at"] < t:
            conn.execute("UPDATE leases SET holder = ?, expires_at = ? WHERE name = ?", (worker_id, t + ttl, name))
            ok = True
        else:
            ok = False
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return ok


def owns(conn: sqlite3.Connection, worker_id: str, event_id: int, name: str = config.INBOX_NAME,
         ttl: float = config.LEASE_SECONDS) -> bool:
    """Does this worker still hold the lease AND the claim on this event?

    Checked before every tool execution and again at commit, so a worker that
    was slow enough to lose its lease cannot act or commit on stale ownership.
    Outside a transaction it also renews the lease (activity keeps a live run
    alive; a stuck one loses it). Inside the commit transaction the write lock
    is already held, so nobody can take the lease between this check and COMMIT.
    """
    if conn.in_transaction:
        row = conn.execute("SELECT holder, expires_at FROM leases WHERE name = ?", (name,)).fetchone()
        if row is None or row["holder"] != worker_id or row["expires_at"] < now():
            return False
    elif not acquire_lease(conn, worker_id, name, ttl):
        return False
    ev = conn.execute("SELECT worker_id, status FROM events WHERE id = ?", (event_id,)).fetchone()
    return ev is not None and ev["worker_id"] == worker_id and ev["status"] == "claimed"


def release_lease(conn: sqlite3.Connection, worker_id: str, name: str = config.INBOX_NAME) -> None:
    conn.execute("DELETE FROM leases WHERE name = ? AND holder = ?", (name, worker_id))


def list_events(conn: sqlite3.Connection, limit: int = 50) -> list[dict]:
    rows = conn.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [row_to_dict(r) for r in rows]
