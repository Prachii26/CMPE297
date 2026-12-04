"""Outbox and dispatcher: delivery, pacing, retry, and recovery after a crash."""
from __future__ import annotations

import time

from harness import db, outbox
from harness.dispatcher import MAX_ATTEMPTS, Dispatcher, PollingChannel, claim_next, recover
from harness.worker import wait_for


class FlakyChannel(PollingChannel):
    """Fails the first `fail` deliveries, then works."""
    def __init__(self, fail: int) -> None:
        super().__init__("web")
        self.fail = fail
        self.calls = 0

    def deliver(self, message):
        self.calls += 1
        if self.calls <= self.fail:
            raise ConnectionError("channel down")
        super().deliver(message)


def test_dispatcher_delivers_in_order(db_path):
    c = db.connect(db_path)
    ids = [outbox.enqueue(c, "web", "w", f"m{i}") for i in range(3)]
    web = PollingChannel("web")
    d = Dispatcher({"web": web, "console": PollingChannel("console")}, db_path=db_path, pace=0.0, poll=0.01).start()
    assert wait_for(lambda: len(web.delivered) == 3, 5)
    d.stop()
    assert web.delivered == ids
    assert all(r["status"] == "delivered" and r["sent_at"] for r in outbox.list_outbox(c))
    c.close()


def test_burst_is_paced_per_conversation(db_path):
    c = db.connect(db_path)
    for i in range(4):
        outbox.enqueue(c, "web", "busy", f"burst {i}")
    web = PollingChannel("web")
    d = Dispatcher({"web": web}, db_path=db_path, pace=0.3, poll=0.01).start()
    assert wait_for(lambda: len(web.delivered) == 4, 5)
    d.stop()
    sent = sorted(r["sent_at"] for r in outbox.list_outbox(c))
    gaps = [b - a for a, b in zip(sent, sent[1:])]
    assert min(gaps) >= 0.28                     # never faster than the pace
    c.close()


def test_failed_delivery_is_retried(db_path):
    c = db.connect(db_path)
    oid = outbox.enqueue(c, "web", "w", "hello")
    flaky = FlakyChannel(fail=2)
    d = Dispatcher({"web": flaky}, db_path=db_path, pace=0.0, poll=0.01).start()
    assert wait_for(lambda: flaky.delivered == [oid], 5)
    d.stop()
    row = db.row_to_dict(c.execute("SELECT * FROM outbox WHERE id=?", (oid,)).fetchone())
    assert row["status"] == "delivered" and row["attempts"] == 3 and row["error"] is None
    c.close()


def test_gives_up_after_max_attempts(db_path):
    c = db.connect(db_path)
    oid = outbox.enqueue(c, "web", "w", "never")
    d = Dispatcher({"web": FlakyChannel(fail=99)}, db_path=db_path, pace=0.0, poll=0.01).start()
    assert wait_for(lambda: c.execute("SELECT status FROM outbox WHERE id=?", (oid,)).fetchone()[0] == "failed", 5)
    d.stop()
    row = c.execute("SELECT attempts, error FROM outbox WHERE id=?", (oid,)).fetchone()
    assert row[0] == MAX_ATTEMPTS and "channel down" in row[1]
    c.close()


def test_message_survives_a_dispatcher_crash_and_is_delivered_once(db_path):
    """Simulated crash: a dispatcher claims a row (status 'sending') and dies before
    delivering. A new dispatcher recovers it and delivers it exactly once."""
    c = db.connect(db_path)
    oid = outbox.enqueue(c, "web", "w", "important")
    crashed = claim_next(c, {})                      # claimed, then the process "dies"
    assert crashed["id"] == oid
    assert c.execute("SELECT status FROM outbox WHERE id=?", (oid,)).fetchone()[0] == "sending"

    web = PollingChannel("web")
    d = Dispatcher({"web": web}, db_path=db_path, pace=0.0, poll=0.01).start()   # recover() runs on start
    assert wait_for(lambda: web.delivered == [oid], 5)
    time.sleep(0.2)
    d.stop()
    assert web.delivered == [oid]                    # exactly once
    assert c.execute("SELECT status FROM outbox WHERE id=?", (oid,)).fetchone()[0] == "delivered"
    c.close()


def test_unknown_channel_fails_without_crashing(db_path):
    c = db.connect(db_path)
    oid = outbox.enqueue(c, "sms", "w", "no phone here")
    web = PollingChannel("web")
    d = Dispatcher({"web": web}, db_path=db_path, pace=0.0, poll=0.01).start()
    ok = outbox.enqueue(c, "web", "w2", "fine")
    assert wait_for(lambda: web.delivered == [ok], 5)
    d.stop()
    assert "no channel named 'sms'" in c.execute("SELECT error FROM outbox WHERE id=?", (oid,)).fetchone()[0]
    c.close()
