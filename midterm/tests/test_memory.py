"""Memory: files on disk, read at the start of a run, written back at commit,
and still there after a full restart."""
from __future__ import annotations

import pytest

from harness import db, inbox
from harness.memory import MemoryError_, MemoryStore
from harness.worker import Worker, wait_for
from runners.scripted import ScriptedRunner


def _run(db_path, tmp_path, texts, mem):
    w = Worker(ScriptedRunner(), db_path=db_path, sessions_dir=tmp_path / "s", memory_dir=mem, poll=0.01).start()
    c = db.connect(db_path)
    ids = [inbox.add_event(c, "user", {"text": t, "channel": "web", "conversation": "m"}) for t in texts]
    assert wait_for(lambda: all(c.execute("SELECT status FROM events WHERE id=?", (i,)).fetchone()[0] == "done" for i in ids), 8)
    w.stop()
    bodies = [r[0] for r in c.execute("SELECT body FROM outbox ORDER BY id").fetchall()]
    c.close()
    return bodies


def test_layout_is_created_with_profile_notes_and_topics(tmp_path):
    m = MemoryStore(tmp_path / "mem")
    m.ensure()
    assert {"profile.md", "notes.md", "topics/README.md"} <= set(m.snapshot())


def test_memory_survives_a_full_restart(db_path, tmp_path):
    mem = tmp_path / "mem"
    _run(db_path, tmp_path, ["my name is Prachi", "remember that the demo is on Friday",
                             "note about cmpe297: the inbox has one worker"], mem)

    # "restart": brand-new database file, brand-new worker; only the files on disk remain
    fresh_db = tmp_path / "fresh.db"
    db.init(fresh_db)
    bodies = _run(fresh_db, tmp_path, ["what do you remember?", "hi"], mem)
    assert "your name is Prachi" in bodies[0]
    assert "the demo is on Friday" in bodies[0] and "cmpe297" in bodies[0]
    assert bodies[1].startswith("Hi Prachi!")
    assert (mem / "topics" / "cmpe297.md").read_text(encoding="utf-8").strip().endswith("the inbox has one worker")


def test_memory_writes_go_through_the_gateway(db_path, tmp_path):
    _run(db_path, tmp_path, ["remember that tea beats coffee"], tmp_path / "mem")
    c = db.connect(db_path)
    row = c.execute("SELECT tool, tier, outcome FROM audit WHERE tool='memory_write'").fetchone()
    assert tuple(row) == ("memory_write", "allow", "executed")
    c.close()


@pytest.mark.parametrize("bad", ["../escape.md", "topics/../../escape.md", "/abs.md", "C:/x.md", "notes.txt", ""])
def test_paths_cannot_escape_memory(tmp_path, bad):
    m = MemoryStore(tmp_path / "mem")
    m.ensure()
    with pytest.raises(MemoryError_):
        m.write(bad, "x")
