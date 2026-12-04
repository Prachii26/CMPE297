"""Timers and the scheduler: timers write events into the inbox, never run anything."""
from __future__ import annotations

import time
from datetime import datetime

import pytest

from harness import db, inbox, timers
from harness.worker import Worker, wait_for
from runners.scripted import ScriptedRunner


def test_followup_fires_into_the_inbox_once(conn):
    tid = timers.add_followup(conn, 1, {"text": "stretch", "channel": "web", "conversation": "web"})
    assert timers.fire_due(conn, at=time.time()) == []                 # not due yet
    fired = timers.fire_due(conn, at=time.time() + 2)
    assert len(fired) == 1
    ev = db.row_to_dict(conn.execute("SELECT * FROM events WHERE id=?", (fired[0],)).fetchone())
    assert ev["source"] == "timer" and ev["status"] == "pending"        # queued, not run
    assert ev["payload"]["text"] == "stretch" and ev["payload"]["timer_id"] == tid
    assert timers.fire_due(conn, at=time.time() + 3) == []             # a follow-up fires once
    row = conn.execute("SELECT enabled, fire_count FROM timers WHERE id=?", (tid,)).fetchone()
    assert tuple(row) == (0, 1)


def test_schedule_fires_repeatedly_and_advances(conn):
    tid = timers.add_schedule(conn, "@every 10s", {"text": "build check"})
    t0 = conn.execute("SELECT fire_at FROM timers WHERE id=?", (tid,)).fetchone()[0]
    assert len(timers.fire_due(conn, at=t0 + 0.1)) == 1
    t1 = conn.execute("SELECT fire_at FROM timers WHERE id=?", (tid,)).fetchone()[0]
    assert t1 == pytest.approx(t0 + 0.1 + 10, abs=0.01)
    assert len(timers.fire_due(conn, at=t1 + 0.1)) == 1
    row = conn.execute("SELECT enabled, fire_count FROM timers WHERE id=?", (tid,)).fetchone()
    assert tuple(row) == (1, 2)


def test_same_occurrence_never_fires_twice(conn):
    timers.add_followup(conn, 1, {"text": "x"})
    later = time.time() + 2
    first = timers.fire_due(conn, at=later)
    second = timers.fire_due(conn, at=later)                         # e.g. a second scheduler
    assert len(first) == 1 and second == []
    assert conn.execute("SELECT COUNT(*) FROM events WHERE source='timer'").fetchone()[0] == 1


def test_cancelled_timer_does_not_fire(conn):
    tid = timers.add_followup(conn, 1, {"text": "x"})
    assert timers.cancel(conn, tid)
    assert timers.fire_due(conn, at=time.time() + 5) == []


def test_cron_next_fire():
    base = datetime(2026, 12, 4, 9, 7).timestamp()                  # a Friday, 09:07
    assert datetime.fromtimestamp(timers.next_fire("*/15 * * * *", base)).strftime("%H:%M") == "09:15"
    assert datetime.fromtimestamp(timers.next_fire("0 9 * * 1", base)).strftime("%a %H:%M") == "Mon 09:00"
    assert datetime.fromtimestamp(timers.next_fire("30 17 * * 1-5", base)).strftime("%H:%M") == "17:30"
    with pytest.raises(ValueError):
        timers.next_fire("61 * * * *", base)
    with pytest.raises(ValueError):
        timers.next_fire("@every 1s", base)


def test_agent_sets_its_own_timer_and_it_comes_back(db_path, tmp_path):
    """The always-on loop end to end: a user asks for a reminder, the agent sets a
    timer through its tool, the scheduler fires it into the inbox, and a second
    run delivers the reminder."""
    w = Worker(ScriptedRunner(), db_path=db_path, sessions_dir=tmp_path / "s", memory_dir=tmp_path / "m", poll=0.01).start()
    s = timers.Scheduler(db_path=db_path, poll=0.1).start()
    c = db.connect(db_path)
    inbox.add_event(c, "user", {"text": "remind me in 1 seconds to stretch", "channel": "web", "conversation": "t"})
    assert wait_for(lambda: c.execute("SELECT COUNT(*) FROM events WHERE source='timer' AND status='done'").fetchone()[0] == 1, 8)
    s.stop(); w.stop()
    bodies = [r[0] for r in c.execute("SELECT body FROM outbox ORDER BY id").fetchall()]
    assert bodies[0].startswith("Okay, timer #1 set: follow-up in 1s")
    assert bodies[1] == "Reminder: stretch. (timer #1)"
    audit = [tuple(r) for r in c.execute("SELECT tool, outcome FROM audit").fetchall()]
    assert ("set_timer", "executed") in audit
    c.close()
