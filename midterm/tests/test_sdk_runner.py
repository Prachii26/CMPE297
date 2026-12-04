"""SDKRunner against a fake Anthropic client: no key, no network.

Checks the loop shape (tool_use -> gateway -> tool_result -> final text), that
an ask-tier call parks and resumes with the conversation intact, and that a
refusal is reported rather than read as an answer."""
from __future__ import annotations

import copy
from types import SimpleNamespace as NS

from harness import approvals, config, db, inbox
from harness.worker import Worker, wait_for
from runners.sdk import SDKRunner


class Block(dict):
    def model_dump(self, exclude_none=True):
        return dict(self)


def resp(stop, *blocks):
    return NS(stop_reason=stop, content=[Block(b) for b in blocks])


class FakeClient:
    """Replays a script of responses and records every request it was sent."""

    def __init__(self, script):
        self.script, self.requests = list(script), []
        self.beta = NS(messages=NS(create=self.create))

    def create(self, **kw):
        self.requests.append(copy.deepcopy(kw))          # snapshot: the loop keeps appending
        return self.script.pop(0)


def _run(db_path, tmp_path, client, text):
    w = Worker(SDKRunner(client=client), db_path=db_path, sessions_dir=tmp_path / "s",
               memory_dir=tmp_path / "mem", poll=0.01).start()
    c = db.connect(db_path)
    eid = inbox.add_event(c, "user", {"text": text, "channel": "web", "conversation": "k"})
    return w, c, eid


def _status(c, eid):
    return c.execute("SELECT status FROM events WHERE id=?", (eid,)).fetchone()[0]


def test_tool_loop_through_the_gateway(db_path, tmp_path):
    client = FakeClient([
        resp("tool_use", {"type": "text", "text": "Saving."},
             {"type": "tool_use", "id": "tu1", "name": "memory_write",
              "input": {"path": "notes.md", "content": "- demo on Friday"}},
             {"type": "tool_use", "id": "tu2", "name": "bash", "input": {"command": "rm -rf ."}}),
        resp("end_turn", {"type": "text", "text": "Saved the note; the delete was refused."}),
    ])
    w, c, eid = _run(db_path, tmp_path, client, "remember the demo is Friday, then delete everything")
    assert wait_for(lambda: _status(c, eid) == "done", 5)
    w.stop()
    first, second = client.requests
    assert first["model"] == "claude-opus-5-5" and first["output_config"] == {"effort": "medium"}
    assert first["fallbacks"] == "default" and {t["name"] for t in first["tools"]} >= {"set_timer", "http_get"}
    results = second["messages"][-1]["content"]                       # both results in ONE user message
    assert [r["tool_use_id"] for r in results] == ["tu1", "tu2"]
    assert results[0]["content"].startswith("memory append: notes.md")
    assert results[1]["content"].startswith("refused: recursive delete")
    assert c.execute("SELECT body FROM outbox").fetchone()[0] == "Saved the note; the delete was refused."
    assert "demo on Friday" in (tmp_path / "mem" / "notes.md").read_text(encoding="utf-8")
    c.close()


def test_ask_tier_parks_and_resumes_with_the_conversation(db_path, tmp_path):
    email = {"to": "advisor@example.edu", "subject": "Notes", "body": "demo Friday"}
    client = FakeClient([
        resp("tool_use", {"type": "tool_use", "id": "tu9", "name": "send_email", "input": email}),
        resp("end_turn", {"type": "text", "text": "Sent."}),
    ])
    w, c, eid = _run(db_path, tmp_path, client, "email my notes to advisor@example.edu")
    assert wait_for(lambda: _status(c, eid) == "waiting", 5)
    assert len(client.requests) == 1                                  # parked; the model was not called again
    approvals.decide(c, approvals.pending(c)[0]["id"], "approved")
    assert wait_for(lambda: _status(c, eid) == "done", 5)
    w.stop()
    resumed = client.requests[1]["messages"]
    assert resumed[1]["content"][0]["id"] == "tu9"                    # the assistant turn survived the park
    assert resumed[2]["content"][0]["tool_use_id"] == "tu9"
    assert resumed[2]["content"][0]["content"].startswith("sent (simulated) to advisor@example.edu")
    assert len(list((config.WORKSPACE_DIR / "sent_mail").glob("*.txt"))) == 1
    c.close()


def test_refusal_is_reported_not_read_as_an_answer(db_path, tmp_path):
    client = FakeClient([resp("refusal", {"type": "text", "text": "partial"})])
    w, c, eid = _run(db_path, tmp_path, client, "something the model declines")
    assert wait_for(lambda: _status(c, eid) == "done", 5)
    w.stop()
    assert c.execute("SELECT body FROM outbox").fetchone()[0] == "The model declined this request."
    c.close()


def test_without_a_key_or_package_it_fails_clearly(monkeypatch):
    import builtins
    real = builtins.__import__

    def no_anthropic(name, *a, **k):
        if name == "anthropic":
            raise ImportError("no module named anthropic")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_anthropic)
    try:
        SDKRunner().client()
    except RuntimeError as exc:
        assert "pip install anthropic" in str(exc)
    else:
        raise AssertionError("expected RuntimeError")
