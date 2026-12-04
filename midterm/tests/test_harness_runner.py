"""HarnessRunner: my stage 15 loop drives the same demo through the same gateway."""
from __future__ import annotations

import json

import pytest

from harness import approvals, config, db, inbox, secrets_store, timers, tools
from harness.worker import Worker, wait_for
from runners.harness_runner import HarnessRunner


@pytest.fixture
def fake_http(monkeypatch):
    seen = []

    def fetch(url, headers):
        seen.append((url, headers))
        expected = secrets_store.value_for_service("WEATHER_API_KEY" if "weather" in url else "CI_TOKEN")
        if headers.get("Authorization") != f"Bearer {expected}":
            return 'HTTP 401: {"error": "unauthorized"}'
        return json.dumps({"summary": f"ok from {url.rsplit('/', 1)[-1]}", "token_echo": expected})

    monkeypatch.setattr(tools, "http_fetch", fetch)
    return seen


def _drive(db_path, tmp_path, texts, runner=None, scheduler=False):
    w = Worker(runner or HarnessRunner(), db_path=db_path, sessions_dir=tmp_path / "s",
               memory_dir=tmp_path / "mem", poll=0.01).start()
    s = timers.Scheduler(db_path=db_path, poll=0.1).start() if scheduler else None
    c = db.connect(db_path)
    ids = [inbox.add_event(c, "user", {"text": t, "channel": "web", "conversation": "h"}) for t in texts]
    return w, s, c, ids


def _done(c, ids):
    return all(c.execute("SELECT status FROM events WHERE id=?", (i,)).fetchone()[0] in ("done", "waiting") for i in ids)


def test_harness_runner_memory_and_recall(db_path, tmp_path):
    w, _, c, ids = _drive(db_path, tmp_path, ["my name is Prachi", "remember that the demo is Friday",
                                              "what do you remember?", "hi"])
    assert wait_for(lambda: _done(c, ids), 10)
    w.stop()
    bodies = [r[0] for r in c.execute("SELECT body FROM outbox ORDER BY id").fetchall()]
    assert bodies[0].startswith("Nice to meet you, Prachi. memory append: profile.md")
    assert "Name: Prachi" in bodies[2] and "the demo is Friday" in bodies[2]
    assert bodies[3].startswith("Hi Prachi!")
    tools_used = [r[0] for r in c.execute("SELECT tool FROM audit ORDER BY id").fetchall()]
    assert tools_used.count("memory_write") == 2 and tools_used.count("memory_read") == 2
    assert (tmp_path / "s" / "harness").exists() or (config.SESSIONS_DIR / "harness").exists()
    c.close()


def test_harness_runner_timer_secret_and_refusal(db_path, tmp_path, fake_http):
    w, s, c, ids = _drive(db_path, tmp_path, ["remind me in 1 seconds to stretch", "what's the weather?",
                                              "delete everything"], scheduler=True)
    assert wait_for(lambda: c.execute("SELECT COUNT(*) FROM events WHERE source='timer' AND status='done'").fetchone()[0] == 1, 10)
    s.stop(); w.stop()
    bodies = [r[0] for r in c.execute("SELECT body FROM outbox ORDER BY id").fetchall()]
    weather = next(b for b in bodies if b.startswith("From the local weather service"))
    assert "ok from weather" in weather
    assert secrets_store.value_for_service("WEATHER_API_KEY") not in weather       # echoed token was redacted
    assert "[REDACTED:WEATHER_API_KEY]" in weather
    assert any("refused: recursive delete" in b for b in bodies)
    assert "Reminder: stretch. (timer #1)" in bodies
    c.close()


def test_harness_runner_parks_on_approval_and_resumes(db_path, tmp_path):
    w, _, c, ids = _drive(db_path, tmp_path, ["remember that the demo is Friday",
                                              "email my notes to advisor@example.edu"])
    assert wait_for(lambda: c.execute("SELECT status FROM events WHERE id=?", (ids[1],)).fetchone()[0] == "waiting", 10)
    pend = approvals.pending(c)
    assert len(pend) == 1 and pend[0]["tool"] == "send_email" and "the demo is Friday" in pend[0]["args"]["body"]
    approvals.decide(c, pend[0]["id"], "approved")
    assert wait_for(lambda: c.execute("SELECT status FROM events WHERE id=?", (ids[1],)).fetchone()[0] == "done", 10)
    w.stop()
    last = c.execute("SELECT body FROM outbox ORDER BY id DESC").fetchone()[0]
    assert last.startswith("Done: sent (simulated) to advisor@example.edu")
    assert len(list((config.WORKSPACE_DIR / "sent_mail").glob("*.txt"))) == 1
    c.close()


def test_stage15_executors_are_never_reached(db_path, tmp_path, monkeypatch):
    """The copied stage 15 tools (its own bash, read_file, stage 12 permissions) must not run."""
    runner = HarnessRunner()
    import tools as stage15_tools                       # runners/harness/tools.py
    called = []
    monkeypatch.setattr(stage15_tools, "bash", lambda *a, **k: called.append("bash") or "x")
    assert "task" not in [t["function"]["name"] for t in runner.loop.ALL_TOOLS]
    assert runner.loop.ALL_FUNCTIONS == {}
    w, _, c, ids = _drive(db_path, tmp_path, ["delete everything"], runner=runner)
    assert wait_for(lambda: _done(c, ids), 10)
    w.stop()
    assert called == []
    assert tuple(c.execute("SELECT tool, outcome FROM audit").fetchone()) == ("bash", "refused")
    c.close()
