"""Timers and the scheduler.

A timer is a row: kind ('followup' or 'schedule'), fire_at, an optional
cron spec, a JSON payload and an enabled flag. Timers live in their own
table, separate from the inbox, because the inbox should only ever hold
work that is ready now.

The scheduler never runs anything. Every POLL seconds it looks for enabled
timers whose fire_at has passed and, in one transaction per timer, writes an
event into the inbox (source 'timer') and then either disables the timer
(a follow-up fires once) or advances it to its next occurrence (a
schedule). The dedupe key `timer:<id>:<fire_at>` means a second scheduler
running by mistake cannot fire the same occurrence twice.

Schedules accept a standard five-field cron ("*/5 9-17 * * 1-5") or, for
demos where a minute is too long to wait, "@every 30s" / "@every 5m".
"""
from __future__ import annotations

import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from harness import db, inbox
from harness.db import dumps, now, row_to_dict

POLL_SECONDS = 1.0


# ------------------------------------------------------------------ cron
def _field(spec: str, lo: int, hi: int) -> set[int]:
    out: set[int] = set()
    for part in spec.split(","):
        step = 1
        if "/" in part:
            part, s = part.split("/", 1)
            step = int(s)
        if part in ("*", ""):
            a, b = lo, hi
        elif "-" in part:
            a, b = (int(x) for x in part.split("-", 1))
        else:
            a = b = int(part)
        if a < lo or b > hi or a > b or step < 1:
            raise ValueError(f"cron field {spec!r} out of range {lo}-{hi}")
        out.update(range(a, b + 1, step))
    return out


def parse_every(spec: str) -> float | None:
    m = re.fullmatch(r"@every\s+(\d+)\s*([smh])", spec.strip())
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2)
    seconds = n * {"s": 1, "m": 60, "h": 3600}[unit]
    if seconds < 5:
        raise ValueError("@every must be at least 5 seconds")
    return float(seconds)


def next_fire(spec: str, after: float) -> float:
    """Next occurrence strictly after `after` (epoch seconds, local time for cron)."""
    every = parse_every(spec)
    if every is not None:
        return after + every
    fields = spec.split()
    if len(fields) != 5:
        raise ValueError(f"cron needs 5 fields or '@every Ns': {spec!r}")
    minutes, hours, doms, months, dows = (
        _field(fields[0], 0, 59), _field(fields[1], 0, 23), _field(fields[2], 1, 31),
        _field(fields[3], 1, 12), _field(fields[4], 0, 6))
    t = datetime.fromtimestamp(after).replace(second=0, microsecond=0) + timedelta(minutes=1)
    for _ in range(60 * 24 * 366):                      # at most a year of minutes
        if (t.minute in minutes and t.hour in hours and t.day in doms
                and t.month in months and (t.weekday() + 1) % 7 in dows):
            return t.timestamp()
        t += timedelta(minutes=1)
    raise ValueError(f"cron {spec!r} never fires")


# --------------------------------------------------------------- the table
def add_followup(conn, delay_seconds: float, payload: dict) -> int:
    if delay_seconds < 1:
        raise ValueError("a follow-up needs a delay of at least 1 second")
    cur = conn.execute(
        "INSERT INTO timers (kind, fire_at, cron, payload, enabled, created_at) VALUES ('followup', ?, NULL, ?, 1, ?)",
        (now() + delay_seconds, dumps(payload), now()))
    return cur.lastrowid


def add_schedule(conn, spec: str, payload: dict) -> int:
    first = next_fire(spec, now())                    # validates the spec
    cur = conn.execute(
        "INSERT INTO timers (kind, fire_at, cron, payload, enabled, created_at) VALUES ('schedule', ?, ?, ?, 1, ?)",
        (first, spec, dumps(payload), now()))
    return cur.lastrowid


def cancel(conn, timer_id: int) -> bool:
    return conn.execute("UPDATE timers SET enabled = 0 WHERE id = ? AND enabled = 1", (timer_id,)).rowcount == 1


def list_timers(conn, include_disabled: bool = True) -> list[dict]:
    sql = "SELECT * FROM timers" + ("" if include_disabled else " WHERE enabled = 1") + " ORDER BY enabled DESC, fire_at"
    return [row_to_dict(r) for r in conn.execute(sql).fetchall()]


def fire_due(conn, at: float | None = None) -> list[int]:
    """Turn every due timer into an inbox event. Returns the new event ids."""
    t = at if at is not None else now()
    fired: list[int] = []
    due = conn.execute("SELECT id FROM timers WHERE enabled = 1 AND fire_at <= ? ORDER BY fire_at", (t,)).fetchall()
    for (timer_id,) in due:
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute("SELECT * FROM timers WHERE id = ? AND enabled = 1 AND fire_at <= ?",
                               (timer_id, t)).fetchone()
            if row is None:                             # another scheduler got it first
                conn.execute("ROLLBACK")
                continue
            payload = dict(row_to_dict(row)["payload"])
            payload.update({"timer_id": row["id"], "timer_kind": row["kind"], "scheduled_for": row["fire_at"]})
            event_id = inbox.add_event(conn, "timer", payload,
                                       dedupe_key=f"timer:{row['id']}:{int(row['fire_at'] * 1000)}")
            if row["kind"] == "followup":
                conn.execute("UPDATE timers SET enabled = 0, last_fired_at = ?, fire_count = fire_count + 1 WHERE id = ?",
                             (t, row["id"]))
            else:
                nxt = next_fire(row["cron"], max(t, row["fire_at"]))
                conn.execute("UPDATE timers SET fire_at = ?, last_fired_at = ?, fire_count = fire_count + 1 WHERE id = ?",
                             (nxt, t, row["id"]))
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        if event_id is not None:
            fired.append(event_id)
    return fired


class Scheduler:
    def __init__(self, db_path: Path | None = None, poll: float = POLL_SECONDS) -> None:
        self.db_path = db_path
        self.poll = poll
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> "Scheduler":
        self._thread = threading.Thread(target=self.loop, name="scheduler", daemon=True)
        self._thread.start()
        return self

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)

    def loop(self) -> None:
        conn = db.connect(self.db_path)
        try:
            while not self._stop.is_set():
                fire_due(conn)
                self._stop.wait(self.poll)
        finally:
            conn.close()
