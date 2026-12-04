"""One live end-to-end run of the HarnessRunner against a real model (OpenRouter).

    $env:HARNESS_SCRIPTED = "0"      # this script sets it; shown for clarity
    .\.venv\Scripts\python.exe -m pip install openai
    .\.venv\Scripts\python.exe tools\live_harness_demo.py

Needs OPENROUTER_API_KEY in the environment (never printed). Runs the worker
and the scheduler in this process against a fresh data folder, sends three
demo messages (a memory write, a timer that fires, an email that needs
approval), approves the email exactly as the dashboard button would
(approvals.decide), and writes the full transcript, including which model
served every call, to docs/transcripts/04_harness_live_attempt.md.

One attempt. If it fails for a reason outside the code (rate limit, outage),
the transcript records the error and the run is not retried.
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path

MID = Path(__file__).resolve().parent.parent
RUN_DIR = MID / "data" / f"live-{time.strftime('%Y%m%d-%H%M%S')}"
os.environ.update({"HARNESS_SCRIPTED": "0", "MID_DATA_DIR": str(RUN_DIR), "MID_AGENT_DIR": str(RUN_DIR / "agent")})
sys.path.insert(0, str(MID))

from harness import approvals, config, db, inbox, secrets_store, timers   # noqa: E402
from harness.worker import Worker, wait_for                              # noqa: E402
from runners.harness_runner import HarnessRunner                         # noqa: E402

MESSAGES = [
    "remember that the midterm demo is on Friday",
    "remind me in 20 seconds to stretch",
    "email my notes to advisor@example.edu",
]
OUT = MID / "docs" / "transcripts" / "04_harness_live_attempt.md"


def status(c, eid):
    return c.execute("SELECT status FROM events WHERE id=?", (eid,)).fetchone()[0]


def main() -> int:
    if not os.environ.get("OPENROUTER_API_KEY"):
        print("OPENROUTER_API_KEY is not set")
        return 1
    db.init()
    secrets_store.ensure_demo_secrets()
    runner = HarnessRunner()
    bridge = runner.bridge
    print("route:", ", ".join(bridge.LIVE_ROUTE))
    worker = Worker(runner, poll=0.05, lease_ttl=120.0).start()
    sched = timers.Scheduler(poll=0.5).start()
    c = db.connect()
    log: list[str] = []
    error = None
    t0 = time.time()
    try:
        for text in MESSAGES:
            eid = inbox.add_event(c, "user", {"text": text, "channel": "web", "conversation": "live"})
            log.append(f"you> {text}")
            if not wait_for(lambda: status(c, eid) in ("done", "waiting", "failed"), 180, 0.25):
                raise TimeoutError(f"no result for {text!r} after 180s")
            if status(c, eid) == "failed":
                raise RuntimeError(c.execute("SELECT error FROM events WHERE id=?", (eid,)).fetchone()[0])
            if status(c, eid) == "waiting":
                pend = approvals.pending(c)
                log.append(f"[approval #{pend[0]['id']} for {pend[0]['tool']}: approving, as the dashboard button does]")
                approvals.decide(c, pend[0]["id"], "approved")
                if not wait_for(lambda: status(c, eid) == "done", 180, 0.25):
                    raise TimeoutError("the resumed run did not finish")
        # the timer: wait for it to fire and for its run to finish
        if timers.list_timers(c):
            wait_for(lambda: c.execute("SELECT COUNT(*) FROM events WHERE source='timer' AND status IN ('done','failed')")
                     .fetchone()[0] >= 1, 120, 0.5)
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        traceback.print_exc()
    finally:
        time.sleep(1)
        sched.stop()
        worker.stop()

    events = [db.row_to_dict(r) for r in c.execute("SELECT * FROM events ORDER BY id")]
    outbox = [db.row_to_dict(r) for r in c.execute("SELECT * FROM outbox ORDER BY id")]
    audit = [db.row_to_dict(r) for r in c.execute("SELECT * FROM audit ORDER BY id")]
    apps = [db.row_to_dict(r) for r in c.execute("SELECT * FROM approvals ORDER BY id")]
    tmr = timers.list_timers(c)
    served = list(bridge.SERVED)
    memory = {p.relative_to(config.MEMORY_DIR).as_posix(): p.read_text(encoding="utf-8")
              for p in sorted(config.MEMORY_DIR.rglob("*.md"))}
    sessions = sorted((config.SESSIONS_DIR / "harness").glob("*.jsonl"))
    c.close()

    secret_values = [v for v in (secrets_store.value_for_service(n) for n in secrets_store.names()) if v]
    lines = ["# Live run: HarnessRunner against a real model", "",
             f"Runner: **HarnessRunner** (my assignment2 stage 15 loop, `runners/harness/`) with "
             f"`HARNESS_SCRIPTED=0`, calling OpenRouter. Produced by `tools/live_harness_demo.py` on "
             f"{time.strftime('%Y-%m-%d %H:%M')} in {time.time() - t0:.0f}s.", "",
             f"- Route (stage 16's free-model fallback, tried in order): {', '.join(bridge.LIVE_ROUTE)}",
             f"- **Model(s) that served the calls:** {', '.join(sorted(set(served))) or 'none'} "
             f"({len(served)} model calls)",
             f"- Result: **{'completed' if not error else 'FAILED: ' + error}**", ""]
    lines += ["## Conversation", "", "```text"]
    out_by_event: dict = {}
    for o in outbox:
        out_by_event.setdefault(o["event_id"], []).append(o["body"])
    for e in events:
        p = e["payload"]
        who = {"user": f"you> {p.get('text')}", "timer": f"[timer #{p.get('timer_id')} fired: {p.get('text')}]",
               "approval": f"[approval #{p.get('approval_id')}: {p.get('decision')}]"}.get(e["source"], e["source"])
        lines.append(who)
        for b in out_by_event.get(e["id"], []):
            lines.append(f"agent> {b}")
    lines += ["```", "", "## Tool calls (audit table)", "", "| tool | tier | rule | outcome | args |", "|---|---|---|---|---|"]
    for a in audit:
        lines.append(f"| {a['tool']} | {a['tier']} | {a['rule']} | {a['outcome']} | `{a['args'][:120]}` |")
    lines += ["", "## Approvals", ""]
    for a in apps:
        lines.append(f"- #{a['id']} `{a['tool']}` rule `{a['rule']}`, status **{a['status']}**, "
                     f"sha256 `{a['args_hash'][:16]}…`")
    lines += ["", "## Timers", ""]
    for t in tmr:
        lines.append(f"- #{t['id']} {t['kind']} '{t['payload'].get('text')}', fired {t['fire_count']} time(s)")
    lines += ["", "## Memory after the run", ""]
    for k, v in memory.items():
        lines += [f"`{k}`", "", "```text", v.strip(), "```", ""]
    lines += ["## Full sessions (stage 10 JSONL, one per run)", ""]
    for s in sessions:
        lines += [f"### {s.name}", "", "```json"]
        for raw in s.read_text(encoding="utf-8").splitlines():
            ev = json.loads(raw)
            m = ev.get("message", ev)
            if m.get("role") == "system":
                m = {**m, "content": m["content"][:300] + " …(system prompt truncated)"}
            lines.append(json.dumps(m, ensure_ascii=False))
        lines += ["```", ""]
    text = "\n".join(lines)
    leaked = [v for v in secret_values if v in text]
    text += f"\nSecret values found in this transcript: {len(leaked)}.\n"
    OUT.write_text(text, encoding="utf-8")
    print("wrote", OUT, "| served:", sorted(set(served)), "| error:", error)
    return 0 if not error else 2


if __name__ == "__main__":
    sys.exit(main())
