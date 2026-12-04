# Decisions

One line per judgement call made without asking.

1. Folder is `midterm/` at the repo root, lowercase like `assignment1`–`assignment5` and `short_story`.
2. Vocabulary follows Anthropic's "Building always-on agents" (claude.com/blog/building-always-on-agents) and the neural-agent README: inbox, worker, runner, scheduler, memory, permissions/approvals, secrets, outbox. No neural-agent code was read or copied, only its README and top-level layout.
3. The full SQLite schema (events, timers, outbox, approvals, runs, leases) is created in stage 1 so later primitives add behaviour without migrations.
4. The events table adds worker_id, attempts, dedupe_key and error to the required columns; dedupe_key is UNIQUE because the guide recommends deduping on source ids.
5. Single active worker is enforced twice: a lease row per inbox (only the holder claims, expiry allows takeover after a crash) and an atomic claim (BEGIN IMMEDIATE + UPDATE ... RETURNING), so even two lease holders could not double-run an event.
6. When a worker takes the lease it requeues events left 'claimed' by any other worker, because the previous holder's lease has expired; the inbox is the source of truth.
7. `POST /api/events` is the one HTTP handler that writes events; the console channel uses it too instead of opening the database, so both channels enter the inbox the same way.
8. Until the dispatcher lands (stage 3), channels read pending outbox rows for their conversation and acknowledge them themselves; the dispatcher then takes over delivery and pacing.
9. Each run writes a JSONL transcript to `data/sessions/run_NNNNN.jsonl`, appended as it goes (the stage 10 idea); `data/` is gitignored runtime state.
10. The console channel uses only urllib from the standard library, so it adds no dependencies.
11. FastAPI 0.165 ships local OpenTelemetry instrumentation; it adds exporters only when `FASTAPI_OTEL_AUTO_CONFIGURE=true` is set, so by default nothing leaves the laptop. Nothing here sets that variable.
12. Requirements are pinned to the versions installed and tested: fastapi 0.165.1, uvicorn 0.55.0, pytest 9.2.0, httpx 0.29.0 (httpx is needed by FastAPI's TestClient).
13. Approvals (stage 3) will follow the guide's deferred-tool-call pattern: the run parks with its state saved, the Approve/Deny click writes an `approval` event into the inbox, and that event resumes the run. The run stays blocked until the answer, and the single worker is free meanwhile.
