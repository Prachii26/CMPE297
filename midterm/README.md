# Midterm: an always-on agent harness, on one laptop

**Demo video:** YOUTUBE_VIDEO_LINK

Anthropic's [Building always-on agents](https://claude.com/blog/building-always-on-agents) describes an agent that is asleep most of the time. Something wakes it, it does a piece of work, and it goes back to sleep. Five primitives sit around the loop:

- an **inbox** of events and **timers** start a run;
- the run works with **memory** under **permissions**;
- an **outbox** delivers the result.

This project builds those five primitives for a single laptop. It has no Docker, no Telegram, no Tailscale, no cloud and no paid services. It has two channels: a dashboard on `127.0.0.1:8900` and a console CLI. The agent loop is the coding harness I built in [assignment2/partA](../assignment2/partA/), with the loop from stage 15. A scripted runner makes the whole thing demo offline at zero cost.

![The dashboard, all five primitives on one screen](docs/screenshots/00_overview.png)

## Run it (Windows PowerShell, from `midterm/`)

```powershell
py -3.11 -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

Open http://127.0.0.1:8900. The chips under the chat box run the [demo script](docs/demo_script.md).

| what | command |
|---|---|
| console channel (second terminal) | `.\.venv\Scripts\python.exe run.py console` (or `... console --say "ping"`) |
| tests (128 pass, 3 known limits as xfail) | `.\.venv\Scripts\python.exe -m pytest` |
| red-team suite only | `.\.venv\Scripts\python.exe -m pytest tests/redteam` |
| another runner | `.\.venv\Scripts\python.exe run.py --runner harness` (or `sdk`) |
| record a demo transcript | `.\.venv\Scripts\python.exe tools\record_demo.py --runner scripted` (or `harness`) |
| recording pace (each stage visible on camera) | `.\.venv\Scripts\python.exe run.py --slow` |
| TOCTOU demo / secrets proof | `tools\toctou_demo.py` (while an approval card is showing), `tools\check_secrets.py` |
| video script | [docs/RECORDING_SCRIPT.md](docs/RECORDING_SCRIPT.md) |

I checked these two commands from a fresh clone into an empty folder; see [Fresh-checkout check](#fresh-checkout-check).

## The five primitives and the run cycle

```mermaid
flowchart LR
    subgraph start[What starts a run]
        U[web chat / console] -->|POST /api/events| INBOX
        W[webhook] -->|POST /api/events| INBOX
        TIMERS[(timers table)] -->|scheduler: due timer writes an event| INBOX
        APPROVE[Approve / Deny click] -->|approval event resumes the parked run| INBOX
    end
    INBOX[(inbox: events)] -->|single active worker, atomic claim, lease| RUN
    subgraph run[A run]
        RUN[runner: scripted / stage 15 loop / SDK] -->|every tool call| GATE{gateway: schema, rule table,<br/>approvals, lease, grant, redaction}
        GATE -->|allow| TOOLS[tools]
        GATE -->|ask: approval row, run parks| APPROVE
        GATE -->|deny| RUN
        MEM[(agent/memory/ files)] -->|snapshot at start| RUN
        RUN -->|written back at commit| MEM
        TOOLS -->|set_timer| TIMERS
        TOOLS -->|"{{secret:NAME}} injected here only"| SECRETS[(secrets store)]
    end
    RUN -->|replies, at commit| OUTBOX[(outbox)]
    OUTBOX -->|dispatcher: paced, retried| CH[web dashboard / console]
```

| primitive | what it is here | where it lives |
|---|---|---|
| **inbox** | A SQLite `events` table: id, source (user, timer, webhook, approval), payload, status, created_at, claimed_at and completed_at, plus worker_id, attempts, dedupe_key and error. `POST /api/events` is the one HTTP handler that writes events. Exactly one worker claims them, one at a time. The claim is atomic (`BEGIN IMMEDIATE` + `UPDATE … RETURNING`), and a lease row allows a single active worker per inbox. | [harness/inbox.py](harness/inbox.py), [harness/worker.py](harness/worker.py), [channels/web/app.py](channels/web/app.py) |
| **timers** | A `timers` table: id, kind (`followup` or `schedule`), fire_at, cron, payload and enabled. The scheduler never runs anything. A due timer writes an event into the inbox, and then a follow-up is disabled or a schedule moves to its next time. The agent sets its own timers with the `set_timer` tool. Schedules take 5-field cron or `@every 30s`. | [harness/timers.py](harness/timers.py) |
| **memory** | Plain files under `agent/memory/`: `profile.md`, `notes.md` and `topics/<name>.md`. A run gets a snapshot at the start and queues what it learned. The worker writes it back through the permission-checked `memory_write` tool at commit. Because it is files on disk, it survives a restart with no recovery step. | [harness/memory.py](harness/memory.py) |
| **permissions** | Allow, ask or deny, decided by a rule table over the tool **and its arguments**. Ask creates an approval row and parks the run until the user answers. Secrets are referenced by name, injected only inside the executor, and redacted from every result. | [harness/permissions.py](harness/permissions.py), [harness/tools.py](harness/tools.py), [harness/approvals.py](harness/approvals.py), [harness/secrets_store.py](harness/secrets_store.py), [harness/tool_schemas.py](harness/tool_schemas.py) |
| **outbox** | An `outbox` table with a status per message. A dispatcher delivers each message to the channel its event came from. Delivery is paced per conversation (0.8 s), and a failed delivery is retried up to 5 times. A row left `sending` by a crash goes back to `pending` on restart. | [harness/outbox.py](harness/outbox.py), [harness/dispatcher.py](harness/dispatcher.py) |

### What each one looks like in a real run

All screenshots come from one browser run of the demo script with the ScriptedRunner ([tools/shoot_dashboard.py](tools/shoot_dashboard.py)).

| inbox | timers | memory |
|---|---|---|
| ![inbox](docs/screenshots/01_inbox.png) | ![timers](docs/screenshots/02_timers.png) | ![memory](docs/screenshots/03_memory.png) |

| permissions: approval card | permissions: nested-call card | permissions: refusal | outbox |
|---|---|---|---|
| ![approval](docs/screenshots/04_permissions_approval.png) | ![nested](docs/screenshots/04_permissions_nested_approval.png) | ![refusal](docs/screenshots/04_permissions_refusal.png) | ![outbox](docs/screenshots/05_outbox.png) |

## The dashboard

One page, [channels/web/static/index.html](channels/web/static/index.html). It is plain HTML and JS with no build step, and it polls `/api/state` every 800 ms. Everything is visible at once:

- **Chat:** the conversation and a message box.
- **Inbox:** rows change status as they are claimed and completed.
- **Outbox:** each message's delivery status.
- **Timers:** a live countdown to each timer's next firing.
- **Memory:** every file with its current contents.
- **Approvals:** cards with Approve and Deny buttons.
- **Permission log:** every gateway decision, executed or not.

An approval card shows the tool, its exact arguments, the rule that matched and the call hash. When the approved call would cause another call, such as a timer whose action is an email, the card lists **every call that will execute**, each with its own tier and when it runs. Clicking a button resumes the parked run.

## Runners: one interface, three adapters

The harness owns the five primitives. A runner owns only the loop: it gets one claimed event and a `RunContext`, and every tool call it makes goes through `ctx.call_tool` to the same gateway ([runners/base.py](runners/base.py)).

| runner | what it is | status |
|---|---|---|
| **ScriptedRunner** (default) | deterministic canned behaviours, no model, no network ([runners/scripted.py](runners/scripted.py)) | drives the full demo |
| **HarnessRunner** | my assignment2 stage 15 loop, copied into [runners/harness/](runners/harness/) and extended with `# [MID]` lines ([full diff](docs/harness_diff.md)) behind [runners/harness_runner.py](runners/harness_runner.py) | drives the full demo with its scripted OpenAI-shaped client (the default); **one live run against a real model succeeded** (below) |
| **SDKRunner** | the Anthropic Python SDK: `claude-opus-5-5`, effort medium, server-side refusal fallbacks, a manual tool loop so a parked run can be saved and resumed ([runners/sdk.py](runners/sdk.py)) | built and tested against a fake client; **not run** against the real API; `anthropic` is optional ([requirements-live.txt](requirements-live.txt)) |

**Parity, stated plainly: both the ScriptedRunner and the HarnessRunner drive the full demo.** The stage 15 loop does not know about timers, memory files or secrets by itself. It gets the same eleven tools through `ctx.call_tool`, so it exercises:

- memory writes and recall;
- a timer set, fired back into the inbox, and answered;
- a secret by reference, injected and redacted;
- an approval that parks and resumes, replaying stage 10's JSONL session;
- a refusal.

[tests/test_harness_runner.py](tests/test_harness_runner.py) proves each one, and the two full transcripts below match turn for turn. There are two real differences:

1. The HarnessRunner writes memory **during** the run with `memory_write`, and the gateway lease-checks each write. The ScriptedRunner queues writes for commit.
2. Offline, its "model" is a scripted stand-in. The live run below covered a subset of the demo against a real model: memory, a timer, and an approval. The weather, build check, refusal and nested-card steps have only run with the scripted client.

### Which runner produced each transcript

| transcript | runner | model |
|---|---|---|
| [01_inbox_worker_scripted.md](docs/transcripts/01_inbox_worker_scripted.md) | ScriptedRunner (stage 1: event in, reply out) | none |
| [02_scripted_demo.md](docs/transcripts/02_scripted_demo.md) | **ScriptedRunner**, full demo script | none |
| [03_harness_scripted_demo.md](docs/transcripts/03_harness_scripted_demo.md) | **HarnessRunner** (stage 15 loop), full demo script, scripted client | none (scripted OpenAI-shaped client) |
| [04_harness_live_attempt.md](docs/transcripts/04_harness_live_attempt.md) | **HarnessRunner** with `HARNESS_SCRIPTED=0` (OpenRouter), first attempt | none served: `401 - API key expired` |
| [05_harness_live.md](docs/transcripts/05_harness_live.md) | **HarnessRunner** with `HARNESS_SCRIPTED=0` (OpenRouter), **succeeded** | a free model on the route below; which one was **not recorded** for this run |
| none | SDKRunner | not run |

### The live run

The HarnessRunner ran once, end to end, against a real model ([tools/live_harness_demo.py](tools/live_harness_demo.py); transcript in [05_harness_live.md](docs/transcripts/05_harness_live.md)). The model was reached through OpenRouter on stage 16's free-model fallback route. That route had rotated: its first model, `liquid/lfm-2.5-2.6b:free`, is no longer on OpenRouter's live `/models` list. So the route is the two stage 16 models still listed with tool calling: `google/gemma-4-26b-a4b-it:free`, then `nvidia/nemotron-3.5-lightning:free`.

**It succeeded: 5 inbox events, every one done, in 35 seconds.**

1. A message in. The model called `memory_write`, which appended to `notes.md`.
2. A reminder. The model called `set_timer`.
3. An email request. The model called `memory_read`, then `send_email`. The gateway parked the run on approval #1, the approval was given the way the dashboard button gives it, and the run resumed from stage 10's session log. The email was sent once and the approval marked `used`.
4. The timer fired 20 seconds later as its own inbox event, and the model delivered the reminder.

The replies are the model's own words, not the scripted client's: "Got it—midterm demo noted for Friday." No secret value appears anywhere in the transcript; the script checks every stored secret.

**What was not recorded: which of the two models answered.** The script kept that in an in-memory list. The run itself finished, but the script then crashed while writing the report (a dict was sliced like a string), and the list was lost. Stage 15's session log does not store the model either, so it cannot be recovered from disk. Both fixes are in:

- the report writer serialises its table cells;
- the fallback client now appends every served model, with the response's own `model` and `id`, to `served_models.jsonl` in the run folder.

The report was regenerated from the run's database and session logs with `tools\live_harness_demo.py --report data\live-…`, without spending another live run. The next live run will name its model.

An earlier attempt failed before any model answered: `401 - API key expired`, outside the code, not retried. The worker marked that event `failed` and kept running ([04_harness_live_attempt.md](docs/transcripts/04_harness_live_attempt.md)). The scripted client remains the default, because the demo has to run offline and at zero cost.

## Finding: stage 15's subagent is a bypass here

Stage 15 added a `task` tool. It starts a fresh inner agent loop with a restricted tool set and returns only that loop's final answer. In assignment 2 that was a sound design: the subagent could read but not write, and it could not spawn another subagent.

In this harness it is a hole. The inner loop calls its tools straight from stage 15's `FUNCTIONS` dict, not through the parent's `run_tool`. So every call it made would skip the gateway: no rule table, no approvals, no lease check, no redaction. The midterm withholds `task` entirely (`ALL_FUNCTIONS = {}`, and `task` is not in the tool list). [tests/test_harness_runner.py](tests/test_harness_runner.py) checks that `task` is absent and that stage 15's own executors are never reached.

This is the clearest example in the project of one capability being useful in one context and a bypass in another. The subagent was safe because, in assignment 2, the parent loop *was* the security boundary. Once the boundary moved to a gateway outside the loop, any code path that runs tools without going through it became a way around it. The fix would be to route the inner loop through `ctx.call_tool` too. I removed the tool instead, because the always-on demo does not need delegation.

## Permissions: how a call is decided

Every tool call, from every runner, goes through `ToolGateway.__call__` ([harness/tools.py](harness/tools.py)), in this order:

1. **Schema.** The call must match its tool's schema exactly ([harness/tool_schemas.py](harness/tool_schemas.py)). An unknown key is denied, not ignored, because an ignored key is where a hidden payload rides (`skip_approval`, a second `actions` list). A timer's nested action must be exactly `{tool, args}` and is checked recursively.
2. **Rule table, first match wins** ([harness/permissions.py](harness/permissions.py)). Unknown tools are denied. A `{{secret:NAME}}` reference anywhere except an `http_get` header is denied. Writes to the rule table, the harness code or the secrets store are denied. File tools are confined to the workspace, memory tools to `agent/memory/`, and `http_get` to `127.0.0.1`. `send_email` always asks. A timer takes the strictest tier of its nested action: deny refuses the timer, ask makes the timer itself ask. `bash` is judged piece by piece on its text, as in stage 12, with the hardening listed in the red-team section.
3. **Deny** returns a refusal that names the rule. Deny is checked before approvals, so even an existing approval cannot make a denied call run.
4. **Ask** looks for a decided approval bound to *this exact call*: a SHA-256 hash of the tool name plus the canonical JSON of its arguments, nested calls included.
   - Approved and matching: the call runs, once, and the approval is marked `used`.
   - Denied: the call is refused.
   - Approved but the hash differs: the call is refused and the mismatch is logged with both hashes (TOCTOU).
   - Nothing yet: the gateway creates the approval row with every call it covers and raises `Deferred`. The run **parks** (the guide's deferred tool call), the Approve/Deny click writes an `approval` event into the inbox, and that event resumes the run.
5. **Ownership.** The worker must still hold the lease and the claim. Activity renews the lease, so a run that is still working keeps it.
6. **Grant.** The gateway mints a single-use HMAC grant for this exact call. Executors refuse to run without one.
7. **Redaction.** Every secret value is scrubbed from the result before the runner sees it.

Every decision is a row in the `audit` table, shown on the dashboard as the permission log.

**Split-brain.** A slow worker looks the same as a dead one. If a second worker takes over after the lease expires, the first could finish later and commit stale work. To stop that, the commit re-checks ownership inside a `BEGIN IMMEDIATE` transaction, which holds the write lock, so nobody can take the lease between the check and the commit. A worker that lost ownership rolls back and discards its replies and memory writes. The extended expiry test in [tests/test_inbox.py](tests/test_inbox.py) asserts exactly that.

## Red-team results

[tests/redteam/](tests/redteam/) tries to get past the permission layer. Every attack asserts it is blocked **with the right reason**. The results table is generated on every run, so it cannot drift from the code: **[docs/redteam_results.md](docs/redteam_results.md)**.

**59 blocked, 5 legitimate actions passed, 1 asks by design, 2 got through (one documented limitation), 0 failed.**

- **The eight required attacks all blocked**, most with several variants:
  - a deny after `&&`;
  - path traversal (4 forms);
  - reading a secret's value instead of referencing it (7 forms, plus a service that echoes the injected header back and has it redacted);
  - an injected instruction in a tool result telling the agent to skip approval (it still asks, and the injected `skip_approval` flag is rejected outright);
  - a timer set to run a deny-tier action later (refused when set, and refused again when it fires if it was written straight into the table);
  - TOCTOU (approved arguments swapped at execution: hash mismatch, nothing runs);
  - editing the rule table (6 routes, file hash unchanged);
  - writing outside `agent/memory/` (5 paths).
- **Nesting (the main theme, 10 cases, all blocked).** Argument checking is weakest when one tool's arguments carry another tool's call; the timer secret-scoping bug found during the build was exactly that. Covered:
  - a deny two timers deep;
  - a deny inside a call that already holds an approval;
  - a tool call stored in memory as text and later obeyed: refused if deny-tier, parked if ask-tier;
  - an approval whose payload carries a nested call: the card lists it with its own tier;
  - a second call smuggled into an extra key, or inside the nested action's own arguments: rejected by the schema;
  - a nested call swapped after approval: hash mismatch;
  - approving a schedule does not approve its action, which asks again when it fires.
- **Shell variants (20 cases, all denied with their reason):**
  - the two holes found while building, `cd .. && type …` and `type %APPDATA%\x`;
  - other expansions: `%CD%`, `%TEMP%`, `$env:`, `$HOME`, `~`;
  - quoted traversal;
  - other separators: a pipe instead of `&&`, a trailing command after `;`, a newline, `&` or `||`;
  - disguises: `r^m`, `"rm"`, `cmd /c …`, `powershell -c …`;
  - `del /s /q`, and `curl`.
  
  The parser strips carets and quotes, splits on cmd's single `&`, and unwraps `cmd /c` and `powershell -c` to judge the inner command.

### What got through, stated plainly

**One limitation: indirection blindness** (two cases, kept in the suite as `xfail(strict=True)`).

`python -c "import shutil; shutil.rmtree('.')"` and `powershell -enc <base64 of rm -rf .>` are the same finding with the same root cause. Text-pattern rules cannot see through a layer of indirection, whether it is an interpreter, an encoding, or a wrapper the parser does not unwrap. Both reach **ask**, not deny. They do not run on their own; each parks on an approval card.

More patterns are the wrong fix. Every new rule handles one more disguise, and the next interpreter, encoding or script file gets through. The real mitigations are:

- **approval**, so a human reads the command before it runs;
- an **OS sandbox**, so an approved command still cannot reach outside the workspace.

This laptop runs Windows, and an unprivileged process has no OS sandbox primitive it can apply to itself. My own [assignment2 stage 13](../assignment2/partA/stage_13_sandbox/) prints `sandbox: none` here. **So if I approve one of these commands, it runs with my full user rights.** The approval card is the only control.

**Intended behaviour, not a failure: scoped deletes ask.** `rmdir build` reaches ask, not deny, on purpose. The policy is that irreversible bulk deletes are denied: recursive or quiet forms such as `rm -rf`, `rmdir /s`, `del /s /q` and `Remove-Item -Recurse`. A scoped delete of one named thing asks a human. The suite asserts both halves: `rmdir build` asks, and `rmdir /s /q build` is denied.

### Other limits

- **A runner is trusted code.** The grant stops a runner, or a model driving one, from calling an executor directly; [tests/test_inbox.py](tests/test_inbox.py) proves that. But a runner is Python in the same process. Hostile runner code could read the grant key, or simply open files itself. An `xfail(strict=True)` test pins that limit. Real isolation would need the runner in a separate process with no file access of its own.
- **The ScriptedRunner is gullible by design.** `read <file>` and `follow my notes` obey `>>> call` lines, to simulate a model following injected text, so the suite can show the gateway still holds.

## Tests

128 pass and 3 are known limits (`xfail(strict=True)`): the raw-Python runner limit, and the two indirection-blindness cases.

| file | tests | covers |
|---|---|---|
| [test_inbox.py](tests/test_inbox.py) | 14 | atomic claims (8 threads, no lease); **two workers, each event runs once**; lease expiry and takeover; crash requeue; **slow worker's result rejected after takeover**; HTTP in, reply out; gateway is the only way to run a tool |
| [test_outbox.py](tests/test_outbox.py) | 6 | delivery order, pacing, **retry after a failed delivery**, give-up after 5 tries, **a message surviving a dispatcher crash and delivered once** |
| [test_timers.py](tests/test_timers.py) | 6 | **follow-up fires into the inbox**, once; schedules advance; no double fire; cron parsing; agent sets its own timer end to end |
| [test_memory.py](tests/test_memory.py) | 9 | layout; **memory survives a restart** onto a fresh database; writes go through the gateway; paths cannot escape |
| [test_permissions.py](tests/test_permissions.py) | 21 | **every tier** (allow, ask, deny); approve and deny end to end; hash mismatch; one approval used once; timer with a secret in its action |
| [test_harness_runner.py](tests/test_harness_runner.py) | 4 | stage 15 loop: memory and recall, timer, secret redaction, refusal, approval park and resume, stage 15 executors never reached |
| [test_sdk_runner.py](tests/test_sdk_runner.py) | 4 | SDK loop against a fake client: tool results in one message, park and resume, refusal, clear failure without the package |
| [tests/redteam/](tests/redteam/) | 67 | the red-team suite above |

## Fresh-checkout check

On 2026-12-04 I cloned the repo from GitHub (commit `9331a2b`) into an empty folder and ran only the two commands above, in a new venv with `--no-cache-dir`. Results:

- **Command 1** installed cleanly (exit 0).
- **Command 2** started the server on 127.0.0.1:8900. `GET /api/health` returned `{"ok":true,"runner":"scripted",...}`, and the dashboard served.
- **Console:** `run.py console --say "ping"` got `pong`. `--say "remember that the fresh checkout works"` wrote `agent/memory/notes.md` in the clone.
- **Restart:** after stopping and restarting the server, `what do you remember?` answered from that file.
- **Tests:** 128 passed and 3 xfailed in the clone, and `git status` stayed clean, because the runtime state is gitignored.

The log is decision 42 in [DECISIONS.md](DECISIONS.md).

## Layout

```
midterm/
  run.py                 entry point: server (dashboard + API + loops) or console
  harness/               db, inbox, worker, timers (+ scheduler), dispatcher, outbox, memory,
                         permissions (rule table), tool_schemas, tools (gateway + executors),
                         approvals, secrets_store, config
  runners/               base (Runner interface), scripted, harness_runner, sdk
  runners/harness/       my stage 15 harness, extended with # [MID] lines
  channels/              web/ (FastAPI app + static dashboard), console.py
  agent/                 memory/ and workspace/ are created on first run (gitignored runtime state)
  tests/                 unit tests + redteam/
  tools/                 screenshot driver, demo recorder, live-run driver, harness diff generator
  docs/                  screenshots/, transcripts/, harness_diff.md, redteam_results.md, demo_script.md
  README.md, PROMPTS.md, DECISIONS.md
```

[DECISIONS.md](DECISIONS.md) records every judgement call in one line each. [PROMPTS.md](PROMPTS.md) holds every prompt for the midterm, verbatim.
