"""Inbox and worker: atomic claims, the single-worker lease, crash recovery,
and an event going in through HTTP and a reply coming out."""
from __future__ import annotations

import threading
import time
from collections import Counter

from fastapi.testclient import TestClient

from harness import db, inbox
from harness.worker import Worker, wait_for
from runners.base import RunContext, RunResult
from runners.scripted import ScriptedRunner


class CountingRunner:
    """Records every event it runs, and is slow enough that races would show."""
    name = "counting"

    def __init__(self) -> None:
        self.calls: Counter = Counter()
        self.lock = threading.Lock()

    def run(self, ctx: RunContext) -> RunResult:
        with self.lock:
            self.calls[ctx.event["id"]] += 1
        time.sleep(0.005)
        ctx.send(f"ran {ctx.event['id']}")
        return RunResult()


def test_add_and_claim_in_order(conn):
    a = inbox.add_event(conn, "user", {"text": "one"})
    b = inbox.add_event(conn, "user", {"text": "two"})
    first = inbox.claim_next(conn, "w1")
    assert first["id"] == a and first["status"] == "claimed" and first["payload"]["text"] == "one"
    assert inbox.claim_next(conn, "w1")["id"] == b
    assert inbox.claim_next(conn, "w1") is None


def test_dedupe_key_drops_redelivery(conn):
    assert inbox.add_event(conn, "webhook", {"n": 1}, dedupe_key="gh-123") is not None
    assert inbox.add_event(conn, "webhook", {"n": 1}, dedupe_key="gh-123") is None


def test_claim_is_atomic_without_any_lease(db_path):
    """Even with no lease at all, 8 threads hammering claim_next never get the same event."""
    c = db.connect(db_path)
    for i in range(200):
        inbox.add_event(c, "user", {"text": str(i)})
    c.close()

    claimed: list[int] = []
    lock = threading.Lock()

    def grab(wid):
        cc = db.connect(db_path)
        while True:
            ev = inbox.claim_next(cc, wid)
            if ev is None:
                break
            with lock:
                claimed.append(ev["id"])
        cc.close()

    threads = [threading.Thread(target=grab, args=(f"t{i}",)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(claimed) == 200
    assert len(set(claimed)) == 200            # no event claimed twice


def test_two_workers_each_event_runs_once(db_path, tmp_path):
    """The required test: start two workers on one inbox; every event runs exactly once,
    and only the worker holding the lease runs anything."""
    runner = CountingRunner()
    w1 = Worker(runner, db_path=db_path, worker_id="w1", sessions_dir=tmp_path / "s", poll=0.01).start()
    w2 = Worker(runner, db_path=db_path, worker_id="w2", sessions_dir=tmp_path / "s", poll=0.01).start()
    c = db.connect(db_path)
    ids = [inbox.add_event(c, "user", {"text": f"m{i}"}) for i in range(60)]
    assert wait_for(lambda: c.execute("SELECT COUNT(*) FROM events WHERE status='done'").fetchone()[0] == 60, 20)
    w1.stop(); w2.stop()

    assert all(runner.calls[i] == 1 for i in ids), "an event ran more than once (or never)"
    assert sum(runner.calls.values()) == 60
    # single active worker: exactly one of the two did all the work
    assert sorted([len(w1.processed), len(w2.processed)]) == [0, 60]
    holders = {r[0] for r in c.execute("SELECT DISTINCT worker_id FROM events").fetchall()}
    assert len(holders) == 1
    assert c.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 60
    c.close()


def test_lease_blocks_second_worker_until_it_expires(conn):
    assert inbox.acquire_lease(conn, "w1", ttl=0.3)
    assert not inbox.acquire_lease(conn, "w2", ttl=0.3)      # w1 is alive
    assert inbox.acquire_lease(conn, "w1", ttl=0.3)          # renewal
    time.sleep(0.4)                                          # w1 "crashed": no renewal
    assert inbox.acquire_lease(conn, "w2", ttl=0.3)          # takeover


def test_crashed_workers_claim_is_requeued(db_path, tmp_path):
    """A worker dies holding a claimed event; the replacement runs it."""
    c = db.connect(db_path)
    eid = inbox.add_event(c, "user", {"text": "ping"})
    assert inbox.acquire_lease(c, "dead", ttl=0.2)
    assert inbox.claim_next(c, "dead")["id"] == eid          # claimed, then the process dies
    time.sleep(0.3)
    runner = CountingRunner()
    w = Worker(runner, db_path=db_path, worker_id="fresh", sessions_dir=tmp_path / "s", poll=0.01).start()
    assert wait_for(lambda: c.execute("SELECT status FROM events WHERE id=?", (eid,)).fetchone()[0] == "done", 5)
    w.stop()
    assert runner.calls[eid] == 1
    c.close()


def test_runner_exception_marks_event_failed_and_worker_survives(db_path, tmp_path):
    class Boom:
        name = "boom"
        def run(self, ctx):
            if ctx.text == "boom":
                raise RuntimeError("kaboom")
            ctx.send("fine")
            return RunResult()

    w = Worker(Boom(), db_path=db_path, sessions_dir=tmp_path / "s", poll=0.01).start()
    c = db.connect(db_path)
    bad = inbox.add_event(c, "user", {"text": "boom"})
    good = inbox.add_event(c, "user", {"text": "ok"})
    assert wait_for(lambda: c.execute("SELECT status FROM events WHERE id=?", (good,)).fetchone()[0] == "done", 5)
    w.stop()
    row = c.execute("SELECT status, error FROM events WHERE id=?", (bad,)).fetchone()
    assert row["status"] == "failed" and "kaboom" in row["error"]
    c.close()


def test_http_event_in_reply_out(db_path, tmp_path):
    """End to end through the real HTTP handler, worker and ScriptedRunner."""
    from channels.web.app import create_app
    app = create_app(db_path=db_path, runner_name="scripted", sessions_dir=tmp_path / "s")
    with TestClient(app) as client:
        r = client.post("/api/events", json={"text": "ping", "channel": "console", "conversation": "t1"})
        assert r.status_code == 200 and r.json()["status"] == "queued"
        got = []
        assert wait_for(lambda: bool(got.extend(client.get("/api/conversation/t1").json()) or got), 5)
        assert got[0]["body"] == "pong" and got[0]["channel"] == "console"
        events = client.get("/api/inbox").json()
        assert events[0]["status"] == "done" and events[0]["claimed_at"] and events[0]["completed_at"]
    assert any((tmp_path / "s").glob("run_*.jsonl"))       # per-run JSONL transcript written


def test_scripted_runner_fallback_and_webhook():
    r = ScriptedRunner()
    ctx = RunContext(event={"id": 1, "source": "user", "payload": {"text": "what is this"}}, run_id=1,
                     tool_handler=lambda n, a: "")
    r.run(ctx)
    assert "no behaviour matched" in ctx.replies[0]
    ctx = RunContext(event={"id": 2, "source": "webhook", "payload": {"name": "build"}}, run_id=2,
                     tool_handler=lambda n, a: "")
    r.run(ctx)
    assert ctx.replies == ["Webhook 'build' received."]
