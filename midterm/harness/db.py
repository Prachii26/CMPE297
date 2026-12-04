"""SQLite storage for the always-on harness.

One database file holds the durable tables: the inbox (events), timers,
the outbox, approvals, deferred runs and the worker lease. Memory is NOT
here; it lives as files under agent/memory/ (see harness/memory.py).

Every thread opens its own connection. WAL mode lets the dashboard read
while the worker writes, and `BEGIN IMMEDIATE` is used wherever a
read-then-write has to be atomic (claiming an event, taking the lease).
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from harness import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    source        TEXT    NOT NULL CHECK (source IN ('user', 'timer', 'webhook', 'approval')),
    payload       TEXT    NOT NULL,              -- JSON
    status        TEXT    NOT NULL DEFAULT 'pending'
                          CHECK (status IN ('pending', 'claimed', 'done', 'failed', 'waiting')),
    created_at    REAL    NOT NULL,
    claimed_at    REAL,
    completed_at  REAL,
    worker_id     TEXT,
    attempts      INTEGER NOT NULL DEFAULT 0,
    dedupe_key    TEXT    UNIQUE,                -- the guide: dedupe on source ids
    error         TEXT
);
CREATE INDEX IF NOT EXISTS events_status ON events (status, id);

CREATE TABLE IF NOT EXISTS timers (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    kind          TEXT    NOT NULL CHECK (kind IN ('followup', 'schedule')),
    fire_at       REAL    NOT NULL,              -- next due time (epoch seconds)
    cron          TEXT,                          -- schedules only
    payload       TEXT    NOT NULL,              -- JSON, copied into the event it fires
    enabled       INTEGER NOT NULL DEFAULT 1,
    created_at    REAL    NOT NULL,
    last_fired_at REAL,
    fire_count    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS outbox (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id      INTEGER REFERENCES events (id),
    channel       TEXT    NOT NULL,              -- 'web' or 'console'
    conversation  TEXT    NOT NULL,
    body          TEXT    NOT NULL,
    status        TEXT    NOT NULL DEFAULT 'pending'
                          CHECK (status IN ('pending', 'sending', 'delivered', 'failed')),
    attempts      INTEGER NOT NULL DEFAULT 0,
    created_at    REAL    NOT NULL,
    sent_at       REAL,
    error         TEXT
);
CREATE INDEX IF NOT EXISTS outbox_status ON outbox (status, id);

CREATE TABLE IF NOT EXISTS approvals (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id        INTEGER,
    tool          TEXT    NOT NULL,
    args          TEXT    NOT NULL,              -- JSON, exactly what was shown to the user
    args_hash     TEXT    NOT NULL,              -- sha256 of the canonical args (TOCTOU check)
    rule          TEXT    NOT NULL,              -- the rule that matched
    calls         TEXT,                          -- JSON: every call this approval will cause, nested included
    status        TEXT    NOT NULL DEFAULT 'pending'
                          CHECK (status IN ('pending', 'approved', 'denied', 'used')),
    created_at    REAL    NOT NULL,
    decided_at    REAL
);

CREATE TABLE IF NOT EXISTS runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id      INTEGER REFERENCES events (id),
    runner        TEXT    NOT NULL,
    status        TEXT    NOT NULL,              -- 'running', 'done', 'waiting', 'failed'
    state         TEXT,                          -- JSON: what a deferred run needs to resume
    started_at    REAL    NOT NULL,
    finished_at   REAL
);

CREATE TABLE IF NOT EXISTS audit (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id        INTEGER,
    tool          TEXT    NOT NULL,
    args          TEXT    NOT NULL,              -- JSON (secret references, never values)
    tier          TEXT    NOT NULL,
    rule          TEXT    NOT NULL,
    outcome       TEXT    NOT NULL,              -- executed / refused / waiting / discarded
    detail        TEXT,
    created_at    REAL    NOT NULL
);

CREATE TABLE IF NOT EXISTS leases (
    name          TEXT PRIMARY KEY,              -- one row per inbox
    holder        TEXT NOT NULL,
    expires_at    REAL NOT NULL
);
"""


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = Path(path or config.DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


def init(path: Path | None = None) -> None:
    conn = connect(path)
    try:
        conn.executescript(SCHEMA)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(approvals)")}
        if "calls" not in cols:                      # databases created before the column existed
            conn.execute("ALTER TABLE approvals ADD COLUMN calls TEXT")
    finally:
        conn.close()


def now() -> float:
    return time.time()


def dumps(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False)


def row_to_dict(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    for key in ("payload", "args", "state", "calls"):
        if key in d and isinstance(d[key], str):
            try:
                d[key] = json.loads(d[key])
            except ValueError:
                pass
    return d
