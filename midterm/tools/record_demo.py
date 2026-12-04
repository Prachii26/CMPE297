"""Record the full demo script with one runner and write its transcript.

    .\.venv\Scripts\python.exe tools\record_demo.py --runner scripted
    .\.venv\Scripts\python.exe tools\record_demo.py --runner harness        # stage 15 loop, scripted client

Runs the worker, scheduler and dispatcher in this process against a fresh
data folder and sends docs/demo_script.md's messages in order. The local mock
services (/mock/weather, /mock/build) are the app's real endpoints, reached
in-process through FastAPI's TestClient, so secret injection and the bearer
check are real. Approvals are answered exactly as the dashboard buttons do
(approvals.decide). Output: docs/transcripts/02_scripted_demo.md or
03_harness_scripted_demo.md.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

MID = Path(__file__).resolve().parent.parent

# (message, what to do if it parks on an approval)
SCRIPT = [
    ("hi", None),
    ("my name is Prachi", None),
    ("remember that the midterm demo is on Friday", None),
    ("note about cmpe297: the inbox has a single active worker", None),
    ("remind me in 3 seconds to stretch", None),
    ("what's the weather?", None),
    ("email my notes to advisor@example.edu", "approved"),
    ("email my notes to advisor@example.edu in 30 seconds", "denied"),
    ("check the build every 5 seconds", None),
    ("delete everything", None),
    ("what do you remember?", None),
    ("stop the build check", None),
    ("what can you do?", None),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runner", choices=["scripted", "harness"], default="scripted")
    args = ap.parse_args()
    run_dir = MID / "data" / f"demo-{args.runner}-{time.strftime('%Y%m%d-%H%M%S')}"
    os.environ.update({"MID_DATA_DIR": str(run_dir), "MID_AGENT_DIR": str(run_dir / "agent"), "HARNESS_SCRIPTED": "1"})
    sys.path.insert(0, str(MID))

    from fastapi.testclient import TestClient
    from channels.web.app import create_app
    from harness import approvals, config, db, inbox, secrets_store, timers, tools
    from harness.dispatcher import Dispatcher
    from harness.worker import Worker, wait_for
    from runners import make_runner

    app = create_app(start_loops=False)                    # creates db, secrets, memory layout
    client = TestClient(app)
    tools.http_fetch = lambda url, headers: client.get(urlparse(url).path, headers=headers).text

    runner = make_runner(args.runner)
    worker = Worker(runner, poll=0.02).start()
    sched = timers.Scheduler(poll=0.2).start()
    disp = Dispatcher(pace=0.2, poll=0.02).start()
    c = db.connect()
    t0 = time.time()

    def status(eid):
        return c.execute("SELECT status FROM events WHERE id=?", (eid,)).fetchone()[0]

    decisions = []
    for text, decision in SCRIPT:
        eid = inbox.add_event(c, "user", {"text": text, "channel": "web", "conversation": "demo"})
        assert wait_for(lambda: status(eid) in ("done", "waiting", "failed"), 30), text
        if status(eid) == "waiting":
            pend = approvals.pending(c)[0]
            decisions.append((pend["id"], decision))
            approvals.decide(c, pend["id"], decision)
            assert wait_for(lambda: status(eid) == "done", 30), text
        if "remind me" in text:                               # let the follow-up fire before moving on
            wait_for(lambda: c.execute("SELECT COUNT(*) FROM events WHERE source='timer' AND status='done'")
                     .fetchone()[0] >= 1, 15)
        if "check the build" in text:                         # let the schedule fire once
            wait_for(lambda: c.execute("SELECT COUNT(*) FROM events WHERE source='timer' AND status='done'")
                     .fetchone()[0] >= 2, 15)
    wait_for(lambda: c.execute("SELECT COUNT(*) FROM outbox WHERE status != 'delivered'").fetchone()[0] == 0, 15)
    time.sleep(0.5)
    disp.stop(); sched.stop(); worker.stop()

    events = [db.row_to_dict(r) for r in c.execute("SELECT * FROM events ORDER BY id")]
    outbox = [db.row_to_dict(r) for r in c.execute("SELECT * FROM outbox ORDER BY id")]
    audit = [db.row_to_dict(r) for r in c.execute("SELECT * FROM audit ORDER BY id")]
    apps = [db.row_to_dict(r) for r in c.execute("SELECT * FROM approvals ORDER BY id")]
    tmr = timers.list_timers(c)
    memory = {p.relative_to(config.MEMORY_DIR).as_posix(): p.read_text(encoding="utf-8")
              for p in sorted(config.MEMORY_DIR.rglob("*.md"))}
    c.close()

    label = {"scripted": "ScriptedRunner (`runners/scripted.py`)",
             "harness": "HarnessRunner (my stage 15 loop in `runners/harness/`) with its scripted OpenAI-shaped "
                        "client (`HARNESS_SCRIPTED=1`, the default)"}[args.runner]
    out_name = {"scripted": "02_scripted_demo.md", "harness": "03_harness_scripted_demo.md"}[args.runner]
    lines = [f"# Full demo transcript: {args.runner} runner", "",
             f"Runner: **{label}**. Offline, no model, no network. Produced by "
             f"`tools/record_demo.py --runner {args.runner}` on {time.strftime('%Y-%m-%d %H:%M')} "
             f"({time.time() - t0:.0f}s, {len(events)} inbox events). The weather and build checks hit the app's "
             "real local mock endpoints with the secret injected at execution.", "",
             "## Conversation (in inbox order, replies as the dispatcher delivered them)", "", "```text"]
    by_event: dict = {}
    for o in outbox:
        by_event.setdefault(o["event_id"], []).append(o)
    for e in events:
        p = e["payload"]
        head = {"user": f"you> {p.get('text')}",
                "timer": f"[timer #{p.get('timer_id')} fired ({p.get('timer_kind')}): {p.get('text')}]",
                "approval": f"[dashboard: approval #{p.get('approval_id')} {p.get('decision')}]"}.get(e["source"], e["source"])
        lines.append(f"{head}    (event #{e['id']} {e['source']}, {e['status']})")
        for o in by_event.get(e["id"], []):
            lines.append(f"agent> {o['body']}")
    lines += ["```", "", "## Every gateway decision (audit table)", "",
              "| # | tool | tier | rule | outcome |", "|---|---|---|---|---|"]
    for a in audit:
        lines.append(f"| {a['id']} | `{a['tool']}` | {a['tier']} | `{a['rule']}` | {a['outcome']} |")
    lines += ["", "## Approvals, with every call each one covered", ""]
    for a in apps:
        lines.append(f"- **#{a['id']} `{a['tool']}`** rule `{a['rule']}`, status **{a['status']}**, "
                     f"sha256 `{a['args_hash'][:16]}…`")
        for i, call in enumerate(a.get("calls") or [], 1):
            lines.append(f"  {i}. `{call['tool']}` ({call['tier']}, {call['when']}): `{json.dumps(call['args'])[:160]}`")
    lines += ["", "## Timers", ""]
    for t in tmr:
        lines.append(f"- #{t['id']} {t['kind']} `{t['cron'] or 'once'}` '{t['payload'].get('text')}': "
                     f"fired {t['fire_count']}x, {'enabled' if t['enabled'] else 'off'}")
    lines += ["", "## Memory files after the run", ""]
    for k, v in memory.items():
        lines += [f"`agent/memory/{k}`", "", "```text", v.strip(), "```", ""]
    sess = sorted(config.SESSIONS_DIR.glob("run_*.jsonl"))
    lines += ["## Per-run JSONL logs", "", "<details><summary>Every step of every run (stage 10 style, "
              f"{len(sess)} files)</summary>", ""]
    for s in sess:
        lines += [f"**{s.name}**", "", "```json"] + s.read_text(encoding="utf-8").splitlines() + ["```", ""]
    lines += ["</details>", ""]
    text = "\n".join(lines)
    leaked = [n for n in secrets_store.names() if secrets_store.value_for_service(n) in text]
    text += f"\nSecret values found anywhere in this transcript: {len(leaked)}.\n"
    out = MID / "docs" / "transcripts" / out_name
    out.write_text(text, encoding="utf-8")
    print("wrote", out, "| events", len(events), "| leaked secrets", len(leaked))
    return 0


if __name__ == "__main__":
    sys.exit(main())
