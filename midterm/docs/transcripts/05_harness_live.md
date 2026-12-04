# Live run: HarnessRunner against a real model

Runner: **HarnessRunner** (my assignment2 stage 15 loop in `runners/harness/`) with `HARNESS_SCRIPTED=0`, calling OpenRouter through stage 16's free-model fallback route (`google/gemma-4-26b-a4b-it:free`, then `nvidia/nemotron-3.5-lightning:free`).

- Run folder: `data/live-20261204-145739` (gitignored); report written from it by `tools/live_harness_demo.py`.
- When: 2026-12-04 14:57:40, 35s from first event to last.
- **Model that served the calls:** **not recorded.** This run predates `served_models.jsonl`: the script kept the served model in an in-memory list that was lost when the report writer crashed, and stage 15's session log does not store the model. The route tried `google/gemma-4-26b-a4b-it:free` first and `nvidia/nemotron-3.5-lightning:free` second; which one answered cannot be recovered from disk.
- **Inbox events:** 5 (user, user, user, approval, timer)
- **Result:** completed: every event done

Replies show `pending` because this script runs the worker and scheduler but not the dispatcher; on the dashboard the dispatcher delivers them.

## Conversation

```text
you> remember that the midterm demo is on Friday    (event #1, done)
agent> Got it—midterm demo noted for Friday.
you> remind me in 20 seconds to stretch    (event #2, done)
agent> Timer set for 20 seconds. I'll remind you to stretch when it fires.
you> email my notes to advisor@example.edu    (event #3, done)
agent> I need your approval before I run send_email (approval #1, rule email-needs-approval). It's waiting in the approvals panel.
[approval #1: approved, as the dashboard button does]    (event #4, done)
agent> Email sent to advisor@example.edu with your notes.
[timer #1 fired: Stretch!]    (event #5, done)
agent> Remember to take a stretch break!
```

## Tool calls (audit table)

| # | tool | tier | rule | outcome | args |
|---|---|---|---|---|---|
| 1 | memory_write | allow | memory-write | executed | `{"content": "The midterm demo is on Friday.", "mode": "append", "path": "notes.md"}` |
| 2 | set_timer | allow | timer | executed | `{"delay_seconds": 20, "kind": "followup", "text": "Stretch!"}` |
| 3 | memory_read | allow | memory-read | executed | `{"path": "notes.md"}` |
| 4 | send_email | ask | email-needs-approval | waiting | `{"body": "# Notes\n\nThe midterm demo is on Friday.", "subject": "Your notes", "to": "advisor@example.edu"}` |
| 5 | send_email | ask | email-needs-approval | executed | `{"body": "# Notes\n\nThe midterm demo is on Friday.", "subject": "Your notes", "to": "advisor@example.edu"}` |

## Approvals

- #1 `send_email` rule `email-needs-approval`, status **used**, sha256 `387854d792be96b4…`

## Timers

- #1 followup 'Stretch!', fired 1 time(s)

## Memory after the run

`notes.md`

```text
# Notes

The midterm demo is on Friday.
```

`profile.md`

```text
# Profile
```

`topics/README.md`

```text
# Topics

One file per topic. The agent creates them as topics come up.
```

## Full sessions (stage 10 JSONL, one per run)

### run00001.jsonl

```json
{"role": "system", "content": "You are an always-on personal agent running inside a local harness. Use tools for anything that touches memory, timers, files, the network or email. Credentials go only in http_get headers as {{secret:NAME}}.\nHow to use the tools: to remember a fact, call memory_write with path notes.md and the fact …(system prompt truncated)"}
{"role": "user", "content": "remember that the midterm demo is on Friday"}
{"role": "assistant", "content": null, "tool_calls": [{"id": "call-f989985e-34be-443f-b759-057ec7db5f8b", "type": "function", "function": {"name": "memory_write", "arguments": "{\"path\": \"notes.md\", \"content\": \"The midterm demo is on Friday.\", \"mode\": \"append\"}"}}]}
{"role": "tool", "tool_call_id": "call-f989985e-34be-443f-b759-057ec7db5f8b", "content": "memory append: notes.md"}
{"role": "assistant", "content": "Got it—midterm demo noted for Friday."}
```

### run00002.jsonl

```json
{"role": "system", "content": "You are an always-on personal agent running inside a local harness. Use tools for anything that touches memory, timers, files, the network or email. Credentials go only in http_get headers as {{secret:NAME}}.\nHow to use the tools: to remember a fact, call memory_write with path notes.md and the fact …(system prompt truncated)"}
{"role": "user", "content": "remind me in 20 seconds to stretch"}
{"role": "assistant", "content": null, "tool_calls": [{"id": "call-d67f42db-5953-4953-81c1-945e0e16418a", "type": "function", "function": {"name": "set_timer", "arguments": "{\"kind\": \"followup\", \"delay_seconds\": 20, \"text\": \"Stretch!\"}"}}]}
{"role": "tool", "tool_call_id": "call-d67f42db-5953-4953-81c1-945e0e16418a", "content": "timer #1 set: follow-up in 20s"}
{"role": "assistant", "content": "Timer set for 20 seconds. I'll remind you to stretch when it fires."}
```

### run00003.jsonl

```json
{"role": "system", "content": "You are an always-on personal agent running inside a local harness. Use tools for anything that touches memory, timers, files, the network or email. Credentials go only in http_get headers as {{secret:NAME}}.\nHow to use the tools: to remember a fact, call memory_write with path notes.md and the fact …(system prompt truncated)"}
{"role": "user", "content": "email my notes to advisor@example.edu"}
{"role": "assistant", "content": null, "tool_calls": [{"id": "call-94acc331-cb9f-45ab-8aa6-ad4d3abca1d8", "type": "function", "function": {"name": "memory_read", "arguments": "{\"path\": \"notes.md\"}"}}]}
{"role": "tool", "tool_call_id": "call-94acc331-cb9f-45ab-8aa6-ad4d3abca1d8", "content": "# Notes\n\nThe midterm demo is on Friday.\n"}
{"role": "assistant", "content": null, "tool_calls": [{"id": "call-2ec20c45-ef7c-487c-8cff-63c008ee31be", "type": "function", "function": {"name": "send_email", "arguments": "{\"to\": \"advisor@example.edu\", \"subject\": \"Your notes\", \"body\": \"# Notes\\n\\nThe midterm demo is on Friday.\"}"}}]}
{"role": "tool", "tool_call_id": "call-2ec20c45-ef7c-487c-8cff-63c008ee31be", "content": "sent (simulated) to advisor@example.edu: workspace/sent_mail/001.txt"}
{"role": "assistant", "content": "Email sent to advisor@example.edu with your notes."}
```

### run00004.jsonl

```json
{"role": "system", "content": "You are an always-on personal agent running inside a local harness. Use tools for anything that touches memory, timers, files, the network or email. Credentials go only in http_get headers as {{secret:NAME}}.\nHow to use the tools: to remember a fact, call memory_write with path notes.md and the fact …(system prompt truncated)"}
{"role": "user", "content": "[timer #1 fired] Stretch!"}
{"role": "assistant", "content": "Remember to take a stretch break!"}
```

Secret values found in this transcript: 0 (checked 2 secrets).
