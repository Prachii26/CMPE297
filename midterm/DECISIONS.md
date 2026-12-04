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
14. TOCTOU (prompt 2): each approval row stores sha256 over the tool name plus canonical JSON of its arguments. On resume the gateway recomputes it from the arguments about to run; a mismatch is refused, logged in the audit table with both hashes, and nothing executes. An approval is consumed by its one call (status 'used').
15. Chokepoint (prompt 2): executors run only with a single-use HMAC grant minted by the gateway after the permission, approval and lease checks. Calling an executor directly, forging or replaying a grant raises PermissionError. This stops model-driven and accidental bypass, not hostile Python in the same process (it could read the key or open files itself); the README states that limit and an xfail test pins it.
16. Split-brain (prompt 2): ownership (lease holder + event claim) is re-checked inside the commit's BEGIN IMMEDIATE transaction and before every tool execution; a worker that lost ownership rolls back and discards its replies and memory writes. The lease is renewed on each tool call, so a run making progress keeps it and a stuck one loses it.
17. Approvals follow the guide's deferred tool call: the run parks with its resume state on the runs row, the Approve/Deny click calls approvals.decide(), which writes an `approval` event into the inbox, and the worker resumes the run from that event.
18. Secrets live in data/secrets.json (outside the workspace and memory, and protected by path rules). The only legal slot for a `{{secret:NAME}}` reference is an http_get header, including inside a timer's nested action; values are injected inside the executor and redacted from every result.
19. http_get may only reach 127.0.0.1; the app serves two local mock services (/mock/weather, /mock/build) that check a bearer token against the secrets store, so secret injection is exercised for real with no outside service.
20. send_email is simulated (writes to agent/workspace/sent_mail/) and is always ask-tier, which gives the demo a real approval with no outside service.
21. bash is judged on text, as in stage 12, hardened: compound commands split on && || ; | and newlines, strictest piece wins; `..`, drive letters, UNC paths, env expansion (%VAR%, $, ~) and protected names are denied; anything unrecognised is ask, never allow.
22. A timer's nested action is evaluated when the timer is set (a deny-tier action refuses the timer) and again when it fires, because the fired run calls it through the gateway like any other call.
23. Every gateway decision (executed, refused, waiting, discarded) is a row in an `audit` table, shown on the dashboard as the permission log.
24. Runtime state is gitignored: data/ (database, sessions, secrets) and agent/memory/ + agent/workspace/ (created and seeded on first run from harness/memory.py).
25. The dashboard polls one endpoint (/api/state) every 800 ms instead of SSE: simpler, no build step, and the timer countdown animates client-side every 250 ms.
26. The scripted runner's "read <file>" behaviour obeys '>>> call' lines in the file on purpose, simulating a model that follows an instruction injected into a tool result.
