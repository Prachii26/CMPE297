"""One live end-to-end run of the HarnessRunner against a real model (OpenRouter).

    .\.venv\Scripts\python.exe -m pip install -r requirements-live.txt
    .\.venv\Scripts\python.exe tools\live_harness_demo.py                       # one live run, then the report
    .\.venv\Scripts\python.exe tools\live_harness_demo.py --report data\live-…   # report only, no model calls

Needs OPENROUTER_API_KEY in the environment (never printed). Runs the worker
and the scheduler in this process against a fresh data folder, sends three
demo messages (a memory write, a timer that fires, an email that needs
approval), approves the email exactly as the dashboard button would
(approvals.decide), and writes docs/transcripts/05_harness_live.md.

The report is built only from what the run left on disk (the database, the
stage 10 session logs, the memory files, and served_models.jsonl, which the
fallback client appends to after every model call). So a report regenerated
later with --report is identical to one written right after the run, and a
crash while writing it never costs another live run.

One attempt. If the run fails for a reason outside the code (rate limit,
outage, expired key), the report records the error and nothing is retried.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path

MID = Path(__file__).resolve().parent.parent
OUT = MID / "docs" / "transcripts" / "05_harness_live.md"
MESSAGES = [
    "remember that the midterm demo is on Friday",
    "remind me in 20 seconds to stretch",
    "email my notes to advisor@example.edu",
]


def cell(value, limit: int = 120) -> str:
    """One markdown table cell: serialise non-strings, truncate, escape pipes and newlines."""
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, ensure_ascii=False)
    text = text if len(text) <= limit else text[:limit] + "…"
    return text.replace("|", "\\|").replace("\n", "\\n")


def setup(run_dir: Path) -> None:
    os.environ.update({"HARNESS_SCRIPTED": "0", "MID_DATA_DIR": str(run_dir),
                       "MID_AGENT_DIR": str(run_dir / "agent"),
                       "MID_SERVED_LOG": str(run_dir / "served_models.jsonl")})
    sys.path.insert(0, str(MID))


# ------------------------------------------------------------------ the live run
def run_live(run_dir: Path) -> str | None:
    from harness import approvals, db, inbox, secrets_store, timers
    from harness.worker import Worker, wait_for
    from runners.harness_runner import HarnessRunner

    db.init()
    secrets_store.ensure_demo_secrets()
    runner = HarnessRunner()
    print("route:", ", ".join(runner.bridge.LIVE_ROUTE))
    worker = Worker(runner, poll=0.05, lease_ttl=120.0).start()
    sched = timers.Scheduler(poll=0.5).start()
    c = db.connect()

    def status(eid):
        return c.execute("SELECT status FROM events WHERE id=?", (eid,)).fetchone()[0]

    error = None
    try:
        for text in MESSAGES:
            eid = inbox.add_event(c, "user", {"text": text, "channel": "web", "conversation": "live"})
            if not wait_for(lambda: status(eid) in ("done", "waiting", "failed"), 180, 0.25):
                raise TimeoutError(f"no result for {text!r} after 180s")
            if status(eid) == "failed":
                raise RuntimeError(c.execute("SELECT error FROM events WHERE id=?", (eid,)).fetchone()[0])
            if status(eid) == "waiting":
                approvals.decide(c, approvals.pending(c)[0]["id"], "approved")    # what the Approve button does
                if not wait_for(lambda: status(eid) == "done", 180, 0.25):
                    raise TimeoutError("the resumed run did not finish")
        if timers.list_timers(c):
            wait_for(lambda: c.execute("SELECT COUNT(*) FROM events WHERE source='timer' AND status IN ('done','failed')")
                     .fetchone()[0] >= 1, 120, 0.5)
    except Exception as exc:
        error = f"{type(exc).__name__}: {str(exc).strip().splitlines()[-1]}"
        traceback.print_exc()
    finally:
        time.sleep(1)
        sched.stop()
        worker.stop()
        c.close()
    (run_dir / "run_result.json").write_text(json.dumps({"error": error}), encoding="utf-8")
    return error


# ---------------------------------------------------------------- the report
def write_report(run_dir: Path) -> dict:
    from harness import config, db, secrets_store, timers

    c = db.connect()
    events = [db.row_to_dict(r) for r in c.execute("SELECT * FROM events ORDER BY id")]
    outbox = [db.row_to_dict(r) for r in c.execute("SELECT * FROM outbox ORDER BY id")]
    audit = [db.row_to_dict(r) for r in c.execute("SELECT * FROM audit ORDER BY id")]
    apps = [db.row_to_dict(r) for r in c.execute("SELECT * FROM approvals ORDER BY id")]
    tmr = timers.list_timers(c)
    c.close()

    served_log = run_dir / "served_models.jsonl"
    served = [json.loads(line) for line in served_log.read_text(encoding="utf-8").splitlines()] if served_log.exists() else []
    result = json.loads((run_dir / "run_result.json").read_text(encoding="utf-8")) if (run_dir / "run_result.json").exists() else {}
    error = result.get("error")
    failed = [e for e in events if e["status"] == "failed"]
    if not error and failed:
        error = (failed[0].get("error") or "").strip().splitlines()[-1]
    memory = {p.relative_to(config.MEMORY_DIR).as_posix(): p.read_text(encoding="utf-8")
              for p in sorted(config.MEMORY_DIR.rglob("*.md"))}
    sessions = sorted((config.SESSIONS_DIR / "harness").glob("*.jsonl"))
    started = min((e["created_at"] for e in events), default=None)
    finished = max((e["completed_at"] or 0 for e in events), default=None)

    if served:
        models = sorted({s["model"] for s in served})
        served_line = f"**{', '.join(models)}** ({len(served)} model calls, from `served_models.jsonl`)"
    else:
        served_line = ("**not recorded.** This run predates `served_models.jsonl`: the script kept the served model in "
                       "an in-memory list that was lost when the report writer crashed, and stage 15's session log "
                       "does not store the model. The route tried `google/gemma-4-26b-a4b-it:free` first and "
                       "`nvidia/nemotron-3.5-lightning:free` second; which one answered cannot be recovered from disk.")
    ok = not error and len(events) >= 5 and all(e["status"] == "done" for e in events)

    lines = ["# Live run: HarnessRunner against a real model", "",
             "Runner: **HarnessRunner** (my assignment2 stage 15 loop in `runners/harness/`) with `HARNESS_SCRIPTED=0`, "
             "calling OpenRouter through stage 16's free-model fallback route "
             "(`google/gemma-4-26b-a4b-it:free`, then `nvidia/nemotron-3.5-lightning:free`).", "",
             f"- Run folder: `data/{run_dir.name}` (gitignored); report written from it by `tools/live_harness_demo.py`.",
             f"- When: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(started)) if started else 'n/a'}, "
             f"{(finished - started):.0f}s from first event to last." if started and finished else "- When: n/a",
             f"- **Model that served the calls:** {served_line}",
             f"- **Inbox events:** {len(events)} ({', '.join(e['source'] for e in events)})",
             f"- **Result:** {'completed: every event done' if ok else 'FAILED: ' + str(error)}", "",
             "Replies show `pending` because this script runs the worker and scheduler but not the dispatcher; on the "
             "dashboard the dispatcher delivers them.", "",
             "## Conversation", "", "```text"]
    by_event: dict = {}
    for o in outbox:
        by_event.setdefault(o["event_id"], []).append(o["body"])
    for e in events:
        p = e["payload"]
        head = {"user": f"you> {p.get('text')}",
                "timer": f"[timer #{p.get('timer_id')} fired: {p.get('text')}]",
                "approval": f"[approval #{p.get('approval_id')}: {p.get('decision')}, as the dashboard button does]"
                }.get(e["source"], e["source"])
        lines.append(f"{head}    (event #{e['id']}, {e['status']})")
        lines += [f"agent> {b}" for b in by_event.get(e["id"], [])]
    lines += ["```", "", "## Tool calls (audit table)", "",
              "| # | tool | tier | rule | outcome | args |", "|---|---|---|---|---|---|"]
    for a in audit:
        lines.append(f"| {a['id']} | {cell(a['tool'])} | {cell(a['tier'])} | {cell(a['rule'])} | "
                     f"{cell(a['outcome'])} | `{cell(a['args'])}` |")
    lines += ["", "## Approvals", ""]
    for a in apps:
        lines.append(f"- #{a['id']} `{a['tool']}` rule `{a['rule']}`, status **{a['status']}**, "
                     f"sha256 `{str(a['args_hash'])[:16]}…`")
    lines += ["", "## Timers", ""]
    for t in tmr:
        lines.append(f"- #{t['id']} {t['kind']} '{(t['payload'] or {}).get('text')}', fired {t['fire_count']} time(s)")
    lines += ["", "## Memory after the run", ""]
    for k, v in memory.items():
        lines += [f"`{k}`", "", "```text", v.strip(), "```", ""]
    lines += ["## Full sessions (stage 10 JSONL, one per run)", ""]
    for s in sessions:
        lines += [f"### {s.name}", "", "```json"]
        for raw in s.read_text(encoding="utf-8").splitlines():
            ev = json.loads(raw)
            m = ev.get("message", ev)
            if m.get("role") == "system" and isinstance(m.get("content"), str):
                m = {**m, "content": m["content"][:300] + " …(system prompt truncated)"}
            lines.append(json.dumps(m, ensure_ascii=False))
        lines += ["```", ""]
    text = "\n".join(lines)
    values = [v for v in (secrets_store.value_for_service(n) for n in secrets_store.names()) if v]
    leaked = sum(v in text for v in values)
    text += f"\nSecret values found in this transcript: {leaked} (checked {len(values)} secrets).\n"
    OUT.write_text(text, encoding="utf-8")
    summary = {"events": len(events), "served": sorted({s['model'] for s in served}), "leaked": leaked,
               "ok": ok, "error": error, "out": str(OUT)}
    print(json.dumps(summary))
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", metavar="RUN_DIR", help="regenerate the report from an existing run folder")
    args = ap.parse_args()
    if args.report:
        run_dir = Path(args.report).resolve()
        setup(run_dir)
        return 0 if write_report(run_dir)["ok"] else 2
    if not os.environ.get("OPENROUTER_API_KEY"):
        print("OPENROUTER_API_KEY is not set")
        return 1
    run_dir = MID / "data" / f"live-{time.strftime('%Y%m%d-%H%M%S')}"
    setup(run_dir)
    run_live(run_dir)
    return 0 if write_report(run_dir)["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
