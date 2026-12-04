# Midterm: an always-on agent harness, laptop only

**Demo video:** YOUTUBE_VIDEO_LINK

Status: **stage 1 of the build**. The inbox, the worker, the console channel and the ScriptedRunner work. The outbox dispatcher, timers, memory, permissions, the dashboard, HarnessRunner and the red-team suite come next. This README will be rewritten when they land.

## Run it (Windows PowerShell, from `midterm/`)

```powershell
py -3.11 -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

Then, in a second terminal:

```powershell
.\.venv\Scripts\python.exe run.py console
```

Tests: `.\.venv\Scripts\python.exe -m pytest`

## What works so far

- **Inbox** ([harness/inbox.py](harness/inbox.py)): a SQLite `events` table. `POST /api/events` ([channels/web/app.py](channels/web/app.py)) is the one HTTP handler that writes into it. Claims are atomic, and a lease row allows a single active worker per inbox.
- **Worker** ([harness/worker.py](harness/worker.py)): claims one event at a time and hands it to the runner. It writes the replies to the outbox table and a JSONL transcript per run.
- **Console channel** ([channels/console.py](channels/console.py)): a terminal chat that goes through the same HTTP handler.
- **ScriptedRunner** ([runners/scripted.py](runners/scripted.py)): the offline default runner, behind the Runner interface in [runners/base.py](runners/base.py).

Transcript of a real stage 1 run, produced by the **ScriptedRunner**: [docs/transcripts/01_inbox_worker_scripted.md](docs/transcripts/01_inbox_worker_scripted.md).
