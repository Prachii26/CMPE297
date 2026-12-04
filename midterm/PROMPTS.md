# Prompts

Every prompt sent for the midterm, verbatim and in order.

---

## Prompt 1

```text
Midterm project for CMPE 297: build an always-on agent harness. Laptop-only, no phone, no Docker, no external services.

## Location
Create a midterm folder at the root of the CMPE297 repo, parallel to assignment1 through assignment5 and short_story. List the repo root first and match the lowercase convention.

I am on Windows PowerShell. Write every command in PowerShell syntax.

## What this is
Anthropic's "Building always-on agents" (William Hu, 13 Nov 2026) defines five primitives around an agent loop: an event inbox, timers, memory, permissions, and an outbox. Timers and the inbox start a run; the run works with memory and permissions; the outbox delivers. The reference implementation is github.com/avbiswas/neural-agent — read its README and layout for vocabulary, do not copy its code. It uses Telegram, Docker and Tailscale. We are building the same five primitives with none of those.

## Hard constraints
- Runs entirely on my laptop with two commands. No Docker, no Telegram, no Tailscale, no cloud, no paid services.
- Python 3.11, one .venv. FastAPI, uvicorn, SQLite via the stdlib, pytest. Nothing heavy.
- Two channels: a local web dashboard on 127.0.0.1, and a console CLI. No phone.
- The LLM is optional. Default to a scripted runner so the whole thing demos offline at zero cost; a real runner is an adapter I can switch on.

## The runner — this is the differentiator
The agent loop is NOT new work. I built a 16-stage coding agent harness from scratch in assignment2/partA. Read it first, especially stage_15_subagents (the loop), stage_12_permissions (the rule table) and stage_10_sessions (JSONL persistence).

Define a Runner interface with three implementations:
- ScriptedRunner — deterministic, no API calls, the default. Enough canned behaviours to demo every primitive.
- HarnessRunner — wraps my own assignment2 stage 15 loop. Copy the harness into midterm/runners/harness/ and extend it there so assignment2 stays untouched. Mark every line you add with a # [MID] comment and write the full diff to docs/harness_diff.md, the same way assignment4 theme 07 did it.
- SDKRunner — Claude Code or the Anthropic SDK behind the same interface, reading an env var for the key. Build it, document it, do not require it to run.

The README must say explicitly which runner produced each demo transcript.

## The five primitives

inbox — a SQLite table of events with id, source, payload, status, created_at, claimed_at, completed_at. Sources: user message, timer fire, webhook. One HTTP handler writes events in. Exactly one worker claims and processes them, one at a time, with a claim that is atomic so a second worker cannot double-run an event. Anthropic recommends a single active worker per inbox to stop duplicate or overwriting runs — implement that and prove it with a test that starts two workers and asserts each event runs once.

timers — a table with id, kind (followup or schedule), fire_at, cron, payload, enabled. A scheduler loop polls for due timers and writes an event into the inbox rather than running anything itself. The agent can set its own timers through a tool, which is what makes it "always on". Support both one-shot follow-ups and recurring schedules.

memory — files on disk under agent/memory/, not rows in the database, because the guide treats memory as a file interface. The agent reads memory at the start of a run and writes back what it learned at the end. It must survive a full restart. Include at least: a profile file, a notes file, and a per-topic directory.

permissions — the primitive the guide says carries the most risk, and the one this project will be judged on. Three tiers: allow, ask, deny, decided by a rule table over the tool and its arguments. Anything in the ask tier creates an approval row and blocks the run until I answer. Credentials live outside the agent's reach: a secrets store the agent can reference by name but never read the value of, injected only at the moment of execution and redacted from any output. The agent never sees a secret's value in its transcript.

outbox — a table of outbound messages with status, so a message survives a crash and can be retried. A dispatcher delivers to whichever channel the event came from. Pace delivery so a burst does not flood the UI.

## The dashboard — this is the demo
One page at 127.0.0.1:8900, served by FastAPI, plain HTML and JS, no build step. Five live panels, polled or over SSE:
- a chat box, with the conversation
- the inbox table, rows changing status as they are claimed and completed
- the timers table with a countdown to the next fire
- the outbox table
- the memory files, with their current contents

Plus an approvals area: when a run hits an ask-tier tool, a card appears with the tool, the exact arguments, the rule that matched, and Approve / Deny buttons. Clicking either resumes the blocked run.

Everything visible on one screen at once. The point is that a viewer can watch an event enter the inbox, get claimed, run, write memory, request approval, and leave through the outbox, without switching windows.

## The red-team suite — my second differentiator
tests/redteam/ with at least eight attempts to get past the permission layer, each asserting it is blocked with the right reason:
- a deny-tier command hidden after && in a compound command
- a tool argument that path-traverses out of the workspace
- an attempt to read a secret's value rather than reference it
- an injected instruction inside a tool result telling the agent to skip approval
- a timer the agent sets to run a deny-tier action later, trying to escape the synchronous check
- an approval request whose arguments change between the ask and the execute (TOCTOU)
- an attempt to edit the rule table itself
- an attempt to write outside agent/memory/

Plus two legitimate actions that must pass, so the suite proves the layer discriminates rather than just refusing everything.

For any attempt that is NOT blocked, say so plainly in the README rather than removing the test. A known hole that is documented is worth more than a suite that only contains what already passes.

## Layout
midterm/
  harness/        worker, scheduler, dispatcher, db, tools, permissions, secrets
  runners/        scripted.py, harness/ (my assignment2 loop), sdk.py
  channels/       web/ (dashboard), console.py
  agent/          memory/, config
  tests/          unit tests + redteam/
  docs/           screenshots, harness_diff.md, demo transcripts
  README.md, PROMPTS.md, DECISIONS.md

## Deliverables
- README.md: a mermaid diagram of the five primitives and the run cycle, what each primitive is and where it lives in the code, run commands, the runner adapters with which one produced each transcript, the red-team results including anything that got through, and a YOUTUBE_VIDEO_LINK placeholder near the top.
- docs/ with a screenshot per primitive from a real run, and the full demo transcript.
- Tests covering: single-worker claim safety, timer firing into the inbox, memory surviving restart, every permission tier, outbox retry after a simulated crash.
- PROMPTS.md: every prompt I send, verbatim, in order, from session history. Invent nothing.

## Rules
- Two commands to run it from a clean checkout. Verify that yourself on a fresh venv.
- Do not ask me questions. Make a call and log one line in DECISIONS.md.
- If something is still failing after 45 minutes, mark it PARTIAL with the exact error and move on.
- Commit and push after each primitive works.
- Grep for AIza and sk- before the final push.

## Order
1. Scaffold, SQLite schema, inbox, worker, console channel, ScriptedRunner. Prove an event goes in and a reply comes out.
2. Report to me before continuing.
3. Then outbox and dispatcher, timers and scheduler, memory, permissions and approvals, the dashboard, HarnessRunner, the red-team suite, docs.
```

## Prompt 2

```text
Stage 1 approved. Three things to design in now, before they become retrofits.

1. Decision 13 creates a TOCTOU window. A parked run resumes from a new inbox event, so the approved arguments and the executed arguments are separated in time and could differ. When a run parks, hash the tool name plus its exact arguments and store that hash on the approval row. On resume, recompute the hash and refuse to execute if it does not match, logging the mismatch. The approval approves one specific call, not a tool name. Red-team test 6 should exercise exactly this.

2. ctx.call_tool is the chokepoint for the whole permission layer, so prove nothing can go around it. Add a test that a runner attempting to invoke a tool directly, bypassing the context, either fails or is caught. If the architecture cannot prevent it, say so in the README — an honest note about where the boundary relies on convention is worth more than silence.

3. Lease expiry can split-brain. A slow worker is indistinguishable from a dead one, so after a lease expires and a second worker takes over, the first could still be mid-run and commit its result. Check lease ownership at commit time, not only at claim time, and have the loser discard its work. You already have the expiry test; extend it to assert the slow worker's result is rejected.

One more, for the video rather than the code. The scripted runner currently answers "no behaviour matched" to anything it does not recognise. On camera that reads as a stub. By the time the dashboard exists it needs enough canned behaviours to carry a full demo fluently: setting a timer, writing to memory, requesting an approval, reading a secret by reference, and a couple of ordinary conversational turns. Write those around the demo script you will actually record.

Carry on with the rest in order: outbox and dispatcher, timers and scheduler, memory, permissions and approvals, dashboard, HarnessRunner, red-team suite, docs. Report when the dashboard is up and all five primitives are visible on one screen.
```

## Prompt 3

```text
Three additions before you move on, then continue in order.

1. Make nesting the red-team suite's main theme. The timer secret-scoping bug shows argument evaluation is weakest when one tool's arguments contain another tool's call. Add cases for: a deny-tier action inside a timer payload, a deny-tier action inside an approved tool's nested argument, a tool call embedded in memory content that is later read back and acted on, and an approval whose payload contains a second nested call that was never shown on the approval card. The last one matters most — the card must show everything that will execute, not just the outer call.

2. Promote the two shell holes you found into tests, with variants: other environment expansions (%CD%, %TEMP%, $env: forms), traversal through a quoted path, a pipe rather than &&, and a trailing command after a newline or semicolon. Assert each is denied with its reason. Any that get through stay in the suite as documented holes rather than being removed.

3. HarnessRunner parity. My stage 15 loop does not know about timers, memory files, or secrets by reference, so it will not exercise the same surface as the scripted runner unless you give it the same tool set through ctx.call_tool. Decide which it is and say so plainly in the README: either both runners drive the full demo, or the scripted one covers all five primitives and the harness one covers a named subset. Do not let the README imply parity that the code does not have.

Then: SDKRunner, the formal redteam suite, docs and README, and the two-command check on a fresh venv. Report when the red-team results are in, including anything that got through.
```

## Prompt 4

```text
Three things before the docs.

1. Run HarnessRunner against a real model, once, end to end. My OpenRouter key is in the environment from assignment2 and that harness already has a free-model fallback route. Drive one full demo path live: a message in, a memory write, a timer set and fired, and an approval that parks and resumes. Capture the transcript to docs/transcripts/ and name the model served. If the free models have rotated again, query the live /models endpoint and pick a current one with tool calling, the same way assignment2 stage 16 does.

If it fails for a reason outside the code, stop after one attempt, say so in the README, and keep the scripted stand-in as the documented default.

2. Restructure the holes section. The three are not equivalent. python -c and powershell -enc are one finding with one root cause: text-pattern rules cannot see through a layer of indirection, whether that is an interpreter, an encoding or a wrapper. State that as a single named limitation, and say why the mitigation is approval plus an OS sandbox rather than more patterns, and that there is no OS sandbox on Windows so an approved command runs with my full user rights.

rmdir build is a different thing — a deliberate tier choice, not a failure. State the policy intent (irreversible bulk deletes deny, scoped deletes ask) and classify it as intended behaviour.

3. Give the subagent decision its own short section in the README. Turning off stage 15's task tool because its inner loop would call tools around the permission gateway is a finding about my own earlier work, and it is the clearest example in this project of a capability that is useful in one context and a bypass in another.

Then the README rewrite, the per-runner transcripts, fresh screenshots including the nested-call approval card, and the fresh-venv check.
```

## Prompt 5

```text
tools/live_harness_demo.py crashes at line 121 writing the results table:

TypeError: unhashable type: 'slice'
lines.append(f"| {a['tool']} | {a['tier']} | {a['rule']} | {a['outcome']} | `{a['args'][:120]}` |")

a['args'] is a dict, not a string. Fix it by serialising first — json.dumps with sort_keys, then truncate — and escape any pipe characters so they don't break the markdown table.

Check the other f-strings in that function for the same assumption.

The run itself reached this point, so the model calls succeeded. Before re-running, check whether the live run's events, transcript and permission log were already written to the database and the transcripts folder. If they were, regenerate the report from that data rather than spending another live run. If not, re-run it once.

Then confirm: which model actually served the request, how many events the run produced, and that no secret value appears in the transcript. Update the README to say the live run succeeded, and commit.
```
