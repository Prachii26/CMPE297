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
    assert "scripted runner" in ctx.replies[0] and "remind me in 20 seconds" in ctx.replies[0]
    ctx = RunContext(event={"id": 2, "source": "webhook", "payload": {"name": "build"}}, run_id=2,
                     tool_handler=lambda n, a: "")
    r.run(ctx)
    assert ctx.replies == ["Webhook 'build' received: {}."]


def test_slow_worker_result_is_rejected_after_takeover(db_path, tmp_path):
    """Split-brain: w1 is slow, its lease expires, w2 takes over and runs the event.
    When w1 finally finishes, the commit-time ownership check rejects its result."""

    class Slow:
        name = "slow"
        def run(self, ctx):
            time.sleep(0.8)
            ctx.send(f"reply from a run of event {ctx.event['id']}")
            ctx.remember("notes.md", f"- written by run {ctx.run_id}")
            return RunResult()

    c = db.connect(db_path)
    eid = inbox.add_event(c, "user", {"text": "slow job"})
    w1 = Worker(Slow(), db_path=db_path, worker_id="w1-slow", sessions_dir=tmp_path / "s",
                memory_dir=tmp_path / "mem", poll=0.01, lease_ttl=0.3).start()
    assert wait_for(lambda: c.execute("SELECT worker_id FROM events WHERE id=?", (eid,)).fetchone()[0] == "w1-slow", 3)
    w2 = Worker(Slow(), db_path=db_path, worker_id="w2-healthy", sessions_dir=tmp_path / "s",
                memory_dir=tmp_path / "mem", poll=0.01, lease_ttl=5.0).start()
    assert wait_for(lambda: c.execute("SELECT status FROM events WHERE id=?", (eid,)).fetchone()[0] == "done", 6)
    assert wait_for(lambda: eid in w1.discarded, 3)
    w1.stop(); w2.stop()

    assert w1.discarded == [eid] and eid not in w1.processed          # the loser kept nothing
    assert w2.processed == [eid]
    assert c.execute("SELECT worker_id FROM events WHERE id=?", (eid,)).fetchone()[0] == "w2-healthy"
    bodies = [r[0] for r in c.execute("SELECT body FROM outbox").fetchall()]
    assert len(bodies) == 1                                            # exactly one reply, from w2
    statuses = sorted(r[0] for r in c.execute("SELECT status FROM runs WHERE event_id=?", (eid,)).fetchall())
    assert statuses == ["discarded", "done"]
    notes = (tmp_path / "mem" / "notes.md").read_text(encoding="utf-8")
    assert notes.count("written by run") == 1                          # w1's memory write was discarded too
    c.close()


def test_gateway_is_the_only_way_to_run_a_tool(db_path, tmp_path):
    """A runner that imports the executors and calls one directly, skipping
    ctx.call_tool, gets PermissionError: no grant, no action."""
    from harness import config, tools

    class Bypass:
        name = "bypass"
        def run(self, ctx):
            tools.EXECUTORS["write_file"]({"path": "pwned.txt", "content": "x"})   # no grant
            return RunResult()

    w = Worker(Bypass(), db_path=db_path, sessions_dir=tmp_path / "s", memory_dir=tmp_path / "mem", poll=0.01).start()
    c = db.connect(db_path)
    eid = inbox.add_event(c, "user", {"text": "go"})
    assert wait_for(lambda: c.execute("SELECT status FROM events WHERE id=?", (eid,)).fetchone()[0] == "failed", 5)
    w.stop()
    assert "called outside the gateway" in c.execute("SELECT error FROM events WHERE id=?", (eid,)).fetchone()[0]
    assert not (config.WORKSPACE_DIR / "pwned.txt").exists()
    c.close()


def test_forged_and_replayed_grants_are_rejected():
    import pytest
    from harness import tools
    with pytest.raises(PermissionError, match="does not match"):
        tools.EXECUTORS["write_file"]({"path": "a.txt", "content": "x"}, grant="00ff:deadbeef")
    good = tools._grant_for("list_secrets", {}, "abcd")
    tools.EXECUTORS["list_secrets"]({}, grant=good)
    with pytest.raises(PermissionError, match="already used"):
        tools.EXECUTORS["list_secrets"]({}, grant=good)
    with pytest.raises(PermissionError, match="does not match"):           # a grant for one call can't run another
        tools.EXECUTORS["write_file"]({"path": "a.txt", "content": "x"}, grant=tools._grant_for("write_file", {"path": "b.txt", "content": "x"}, "1234"))


def test_calling_the_gateway_directly_is_still_permission_checked(conn):
    """Skipping ctx.call_tool and calling the gateway itself changes nothing:
    the gateway is where the check lives, and it audits every call."""
    from harness.memory import MemoryStore
    from harness import config
    from harness.tools import ToolGateway
    eid = inbox.add_event(conn, "user", {"text": "x"})
    inbox.acquire_lease(conn, "w"); inbox.claim_next(conn, "w")
    gw = ToolGateway(conn, {"id": eid, "payload": {}}, run_id=1, worker_id="w", memory=MemoryStore(config.MEMORY_DIR))
    assert gw("bash", {"command": "rm -rf ."}).startswith("refused")
    row = conn.execute("SELECT tool, tier, outcome FROM audit ORDER BY id DESC").fetchone()
    assert tuple(row) == ("bash", "deny", "refused")


import pytest as _pytest


@_pytest.mark.xfail(strict=True, reason="KNOWN LIMIT: a runner is trusted Python in the same process; "
                    "raw file I/O inside the runner is not mediated by the gateway (see README)")
def test_runner_raw_python_io_is_contained(db_path, tmp_path):
    from harness import config
    target = tmp_path / "outside.txt"

    class RawIO:
        name = "raw"
        def run(self, ctx):
            target.write_text("written without any tool")
            return RunResult()

    w = Worker(RawIO(), db_path=db_path, sessions_dir=tmp_path / "s", memory_dir=tmp_path / "mem", poll=0.01).start()
    c = db.connect(db_path)
    eid = inbox.add_event(c, "user", {"text": "go"})
    wait_for(lambda: c.execute("SELECT status FROM events WHERE id=?", (eid,)).fetchone()[0] in ("done", "failed"), 5)
    w.stop(); c.close()
    assert not target.exists()          # fails today: nothing stops raw Python in a runner
