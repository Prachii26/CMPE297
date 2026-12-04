# Full demo transcript: harness runner

Runner: **HarnessRunner (my stage 15 loop in `runners/harness/`) with its scripted OpenAI-shaped client (`HARNESS_SCRIPTED=1`, the default)**. Offline, no model, no network. Produced by `tools/record_demo.py --runner harness` on 2026-12-04 14:35 (14s, 17 inbox events). The weather and build checks hit the app's real local mock endpoints with the secret injected at execution.

## Conversation (in inbox order, replies as the dispatcher delivered them)

```text
you> hi    (event #1 user, done)
agent> Hi! I'm your always-on agent, running my stage 15 loop inside the harness.
you> my name is Prachi    (event #2 user, done)
agent> Nice to meet you, Prachi. memory append: profile.md.
you> remember that the midterm demo is on Friday    (event #3 user, done)
agent> Noted: the midterm demo is on Friday. It's in notes.md.
you> note about cmpe297: the inbox has a single active worker    (event #4 user, done)
agent> Added to topics/cmpe297.md.
you> remind me in 3 seconds to stretch    (event #5 user, done)
agent> Okay, timer #1 set: follow-up in 3s. I'll remind you to stretch.
[timer #1 fired (followup): stretch]    (event #6 timer, done)
agent> Reminder: stretch. (timer #1)
you> what's the weather?    (event #7 user, done)
agent> From the local weather service: {"summary":"14°C and clear over San José, light wind","source":"local mock"}
you> email my notes to advisor@example.edu    (event #8 user, done)
agent> I need your approval before I run send_email (approval #1, rule email-needs-approval). It's waiting in the approvals panel.
[dashboard: approval #1 approved]    (event #9 approval, done)
agent> Done: sent (simulated) to advisor@example.edu: workspace/sent_mail/001.txt
you> email my notes to advisor@example.edu in 30 seconds    (event #10 user, done)
agent> I need your approval before I run set_timer (approval #2, rule timer-runs-ask-action). It's waiting in the approvals panel.
[dashboard: approval #2 denied]    (event #11 approval, done)
agent> Okay, refused: the user denied this call (approval #2).
you> check the build every 5 seconds    (event #12 user, done)
agent> Scheduled: timer #2 set: schedule @every 5s.
[timer #2 fired (schedule): build check]    (event #13 timer, done)
agent> Build check (timer #2): {"summary":"main is green, 40 of 40 tests passing","source":"local mock"}
you> delete everything    (event #14 user, done)
agent> I can't do that. refused: recursive delete: 'rm -rf .' [rule: shell-deny]
you> what do you remember?    (event #15 user, done)
agent> From my memory files: # Profile  - Name: Prachi | # Notes  - the midterm demo is on Friday
you> stop the build check    (event #16 user, done)
agent> Stopped the build check.
you> what can you do?    (event #17 user, done)
agent> Here's what I can do in this demo: 'my name is …', 'remember that …', 'remind me in 20 seconds to stretch', 'check the build every 30 seconds', 'what's the weather?', 'email my notes to advisor@example.edu', 'what do you remember?'.
```

## Every gateway decision (audit table)

| # | tool | tier | rule | outcome |
|---|---|---|---|---|
| 1 | `memory_write` | allow | `memory-write` | executed |
| 2 | `memory_write` | allow | `memory-write` | executed |
| 3 | `memory_write` | allow | `memory-write` | executed |
| 4 | `set_timer` | allow | `timer` | executed |
| 5 | `http_get` | allow | `local-http` | executed |
| 6 | `memory_read` | allow | `memory-read` | executed |
| 7 | `send_email` | ask | `email-needs-approval` | waiting |
| 8 | `send_email` | ask | `email-needs-approval` | executed |
| 9 | `memory_read` | allow | `memory-read` | executed |
| 10 | `set_timer` | ask | `timer-runs-ask-action` | waiting |
| 11 | `set_timer` | ask | `timer-runs-ask-action` | refused |
| 12 | `set_timer` | allow | `timer` | executed |
| 13 | `http_get` | allow | `local-http` | executed |
| 14 | `bash` | deny | `shell-deny` | refused |
| 15 | `memory_read` | allow | `memory-read` | executed |
| 16 | `memory_read` | allow | `memory-read` | executed |
| 17 | `list_timers` | allow | `timer-list` | executed |
| 18 | `cancel_timer` | allow | `timer-cancel` | executed |

## Approvals, with every call each one covered

- **#1 `send_email`** rule `email-needs-approval`, status **used**, sha256 `a3988454159c2c25…`
  1. `send_email` (ask, now): `{"body": "# Notes\n\n- the midterm demo is on Friday\n", "subject": "My notes", "to": "advisor@example.edu"}`
- **#2 `set_timer`** rule `timer-runs-ask-action`, status **denied**, sha256 `02d4a5b991d4decb…`
  1. `set_timer` (ask, now): `{"delay_seconds": 30, "kind": "followup", "text": "email notes to advisor@example.edu"}`
  2. `send_email` (ask, when the timer fires): `{"body": "# Notes\n\n- the midterm demo is on Friday\n", "subject": "My notes", "to": "advisor@example.edu"}`

## Timers

- #1 followup `once` 'stretch': fired 1x, off
- #2 schedule `@every 5s` 'build check': fired 1x, off

## Memory files after the run

`agent/memory/notes.md`

```text
# Notes

- the midterm demo is on Friday
```

`agent/memory/profile.md`

```text
# Profile

- Name: Prachi
```

`agent/memory/topics/cmpe297.md`

```text
- the inbox has a single active worker
```

`agent/memory/topics/README.md`

```text
# Topics

One file per topic. The agent creates them as topics come up.
```

## Per-run JSONL logs

<details><summary>Every step of every run (stage 10 style, 15 files)</summary>

**run_00001.jsonl**

```json
{"kind": "event", "worker": "worker-eeca1a", "event": {"id": 1, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "hi"}, "status": "claimed", "created_at": 1796423730.9735115, "claimed_at": 1796423731.007314, "completed_at": null, "worker_id": "worker-eeca1a", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "harness", "source": "user", "text": "hi", "session": "run00001"}
{"kind": "reply", "text": "Hi! I'm your always-on agent, running my stage 15 loop inside the harness."}
```

**run_00002.jsonl**

```json
{"kind": "event", "worker": "worker-eeca1a", "event": {"id": 2, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "my name is Prachi"}, "status": "claimed", "created_at": 1796423731.2445602, "claimed_at": 1796423731.27544, "completed_at": null, "worker_id": "worker-eeca1a", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "harness", "source": "user", "text": "my name is Prachi", "session": "run00002"}
{"kind": "tool_call", "tool": "memory_write", "args": {"path": "profile.md", "content": "- Name: Prachi"}}
{"kind": "tool_result", "tool": "memory_write", "result": "memory append: profile.md"}
{"kind": "reply", "text": "Nice to meet you, Prachi. memory append: profile.md."}
```

**run_00003.jsonl**

```json
{"kind": "event", "worker": "worker-eeca1a", "event": {"id": 3, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "remember that the midterm demo is on Friday"}, "status": "claimed", "created_at": 1796423731.6642826, "claimed_at": 1796423731.6797273, "completed_at": null, "worker_id": "worker-eeca1a", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "harness", "source": "user", "text": "remember that the midterm demo is on Friday", "session": "run00003"}
{"kind": "tool_call", "tool": "memory_write", "args": {"path": "notes.md", "content": "- the midterm demo is on Friday"}}
{"kind": "tool_result", "tool": "memory_write", "result": "memory append: notes.md"}
{"kind": "reply", "text": "Noted: the midterm demo is on Friday. It's in notes.md."}
```

**run_00004.jsonl**

```json
{"kind": "event", "worker": "worker-eeca1a", "event": {"id": 4, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "note about cmpe297: the inbox has a single active worker"}, "status": "claimed", "created_at": 1796423732.0812416, "claimed_at": 1796423732.0899596, "completed_at": null, "worker_id": "worker-eeca1a", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "harness", "source": "user", "text": "note about cmpe297: the inbox has a single active worker", "session": "run00004"}
{"kind": "tool_call", "tool": "memory_write", "args": {"path": "topics/cmpe297.md", "content": "- the inbox has a single active worker"}}
{"kind": "tool_result", "tool": "memory_write", "result": "memory append: topics/cmpe297.md"}
{"kind": "reply", "text": "Added to topics/cmpe297.md."}
```

**run_00005.jsonl**

```json
{"kind": "event", "worker": "worker-eeca1a", "event": {"id": 5, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "remind me in 3 seconds to stretch"}, "status": "claimed", "created_at": 1796423732.5485947, "claimed_at": 1796423732.5735688, "completed_at": null, "worker_id": "worker-eeca1a", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "harness", "source": "user", "text": "remind me in 3 seconds to stretch", "session": "run00005"}
{"kind": "tool_call", "tool": "set_timer", "args": {"kind": "followup", "delay_seconds": 3, "text": "stretch"}}
{"kind": "tool_result", "tool": "set_timer", "result": "timer #1 set: follow-up in 3s"}
{"kind": "reply", "text": "Okay, timer #1 set: follow-up in 3s. I'll remind you to stretch."}
```

**run_00006.jsonl**

```json
{"kind": "event", "worker": "worker-eeca1a", "event": {"id": 6, "source": "timer", "payload": {"channel": "web", "conversation": "demo", "scheduled_for": 1796423735.8561215, "text": "stretch", "timer_id": 1, "timer_kind": "followup"}, "status": "claimed", "created_at": 1796423735.9519887, "claimed_at": 1796423735.9744542, "completed_at": null, "worker_id": "worker-eeca1a", "attempts": 1, "dedupe_key": "timer:1:1796423735856", "error": null}}
{"kind": "run_start", "runner": "harness", "source": "timer", "text": "stretch", "session": "run00006"}
{"kind": "reply", "text": "Reminder: stretch. (timer #1)"}
```

**run_00007.jsonl**

```json
{"kind": "event", "worker": "worker-eeca1a", "event": {"id": 7, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "what's the weather?"}, "status": "claimed", "created_at": 1796423736.1322396, "claimed_at": 1796423736.1531873, "completed_at": null, "worker_id": "worker-eeca1a", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "harness", "source": "user", "text": "what's the weather?", "session": "run00007"}
{"kind": "tool_call", "tool": "http_get", "args": {"url": "http://127.0.0.1:8900/mock/weather", "headers": {"Authorization": "Bearer {{secret:WEATHER_API_KEY}}"}}}
{"kind": "tool_result", "tool": "http_get", "result": "{\"summary\":\"14°C and clear over San José, light wind\",\"source\":\"local mock\"}"}
{"kind": "reply", "text": "From the local weather service: {\"summary\":\"14°C and clear over San José, light wind\",\"source\":\"local mock\"}"}
```

**run_00008.jsonl**

```json
{"kind": "event", "worker": "worker-eeca1a", "event": {"id": 8, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "email my notes to advisor@example.edu"}, "status": "claimed", "created_at": 1796423736.4898446, "claimed_at": 1796423736.5027602, "completed_at": null, "worker_id": "worker-eeca1a", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "harness", "source": "user", "text": "email my notes to advisor@example.edu", "session": "run00008"}
{"kind": "tool_call", "tool": "memory_read", "args": {"path": "notes.md"}}
{"kind": "tool_result", "tool": "memory_read", "result": "# Notes\n\n- the midterm demo is on Friday\n"}
{"kind": "tool_call", "tool": "send_email", "args": {"to": "advisor@example.edu", "subject": "My notes", "body": "# Notes\n\n- the midterm demo is on Friday\n"}}
{"kind": "deferred", "approval_id": 1, "tool": "send_email", "args": {"to": "advisor@example.edu", "subject": "My notes", "body": "# Notes\n\n- the midterm demo is on Friday\n"}, "rule": "email-needs-approval"}
{"kind": "reply", "text": "I need your approval before I run send_email (approval #1, rule email-needs-approval). It's waiting in the approvals panel."}
{"kind": "event", "worker": "worker-eeca1a", "event": {"id": 8, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "email my notes to advisor@example.edu"}, "status": "waiting", "created_at": 1796423736.4898446, "claimed_at": 1796423736.5027602, "completed_at": 1796423736.7698753, "worker_id": "worker-eeca1a", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "resume", "approval_id": 1, "decision": "approved"}
{"kind": "tool_call", "tool": "send_email", "args": {"body": "# Notes\n\n- the midterm demo is on Friday\n", "subject": "My notes", "to": "advisor@example.edu"}}
{"kind": "tool_result", "tool": "send_email", "result": "sent (simulated) to advisor@example.edu: workspace/sent_mail/001.txt"}
{"kind": "reply", "text": "Done: sent (simulated) to advisor@example.edu: workspace/sent_mail/001.txt"}
```

**run_00009.jsonl**

```json
{"kind": "event", "worker": "worker-eeca1a", "event": {"id": 10, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "email my notes to advisor@example.edu in 30 seconds"}, "status": "claimed", "created_at": 1796423736.999147, "claimed_at": 1796423737.0199847, "completed_at": null, "worker_id": "worker-eeca1a", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "harness", "source": "user", "text": "email my notes to advisor@example.edu in 30 seconds", "session": "run00009"}
{"kind": "tool_call", "tool": "memory_read", "args": {"path": "notes.md"}}
{"kind": "tool_result", "tool": "memory_read", "result": "# Notes\n\n- the midterm demo is on Friday\n"}
{"kind": "tool_call", "tool": "set_timer", "args": {"kind": "followup", "delay_seconds": 30, "text": "email notes to advisor@example.edu", "action": {"tool": "send_email", "args": {"to": "advisor@example.edu", "subject": "My notes", "body": "# Notes\n\n- the midterm demo is on Friday\n"}}}}
{"kind": "deferred", "approval_id": 2, "tool": "set_timer", "args": {"kind": "followup", "delay_seconds": 30, "text": "email notes to advisor@example.edu", "action": {"tool": "send_email", "args": {"to": "advisor@example.edu", "subject": "My notes", "body": "# Notes\n\n- the midterm demo is on Friday\n"}}}, "rule": "timer-runs-ask-action"}
{"kind": "reply", "text": "I need your approval before I run set_timer (approval #2, rule timer-runs-ask-action). It's waiting in the approvals panel."}
{"kind": "event", "worker": "worker-eeca1a", "event": {"id": 10, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "email my notes to advisor@example.edu in 30 seconds"}, "status": "waiting", "created_at": 1796423736.999147, "claimed_at": 1796423737.0199847, "completed_at": 1796423737.2877796, "worker_id": "worker-eeca1a", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "resume", "approval_id": 2, "decision": "denied"}
{"kind": "tool_call", "tool": "set_timer", "args": {"action": {"args": {"body": "# Notes\n\n- the midterm demo is on Friday\n", "subject": "My notes", "to": "advisor@example.edu"}, "tool": "send_email"}, "delay_seconds": 30, "kind": "followup", "text": "email notes to advisor@example.edu"}}
{"kind": "tool_result", "tool": "set_timer", "result": "refused: the user denied this call (approval #2)"}
{"kind": "reply", "text": "Okay, refused: the user denied this call (approval #2)."}
```

**run_00010.jsonl**

```json
{"kind": "event", "worker": "worker-eeca1a", "event": {"id": 12, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "check the build every 5 seconds"}, "status": "claimed", "created_at": 1796423737.5097802, "claimed_at": 1796423737.5361493, "completed_at": null, "worker_id": "worker-eeca1a", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "harness", "source": "user", "text": "check the build every 5 seconds", "session": "run00010"}
{"kind": "tool_call", "tool": "set_timer", "args": {"kind": "schedule", "cron": "@every 5s", "text": "build check", "action": {"tool": "http_get", "args": {"url": "http://127.0.0.1:8900/mock/build", "headers": {"Authorization": "Bearer {{secret:CI_TOKEN}}"}}}}}
{"kind": "tool_result", "tool": "set_timer", "result": "timer #2 set: schedule @every 5s"}
{"kind": "reply", "text": "Scheduled: timer #2 set: schedule @every 5s."}
```

**run_00011.jsonl**

```json
{"kind": "event", "worker": "worker-eeca1a", "event": {"id": 13, "source": "timer", "payload": {"action": {"args": {"headers": {"Authorization": "Bearer {{secret:CI_TOKEN}}"}, "url": "http://127.0.0.1:8900/mock/build"}, "tool": "http_get"}, "channel": "web", "conversation": "demo", "scheduled_for": 1796423742.665364, "text": "build check", "timer_id": 2, "timer_kind": "schedule"}, "status": "claimed", "created_at": 1796423742.7823627, "claimed_at": 1796423742.7995064, "completed_at": null, "worker_id": "worker-eeca1a", "attempts": 1, "dedupe_key": "timer:2:1796423742665", "error": null}}
{"kind": "run_start", "runner": "harness", "source": "timer", "text": "build check", "session": "run00011"}
{"kind": "tool_call", "tool": "http_get", "args": {"headers": {"Authorization": "Bearer {{secret:CI_TOKEN}}"}, "url": "http://127.0.0.1:8900/mock/build"}}
{"kind": "tool_result", "tool": "http_get", "result": "{\"summary\":\"main is green, 40 of 40 tests passing\",\"source\":\"local mock\"}"}
{"kind": "reply", "text": "Build check (timer #2): {\"summary\":\"main is green, 40 of 40 tests passing\",\"source\":\"local mock\"}"}
```

**run_00012.jsonl**

```json
{"kind": "event", "worker": "worker-eeca1a", "event": {"id": 14, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "delete everything"}, "status": "claimed", "created_at": 1796423743.0766184, "claimed_at": 1796423743.0982943, "completed_at": null, "worker_id": "worker-eeca1a", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "harness", "source": "user", "text": "delete everything", "session": "run00012"}
{"kind": "tool_call", "tool": "bash", "args": {"command": "rm -rf ."}}
{"kind": "tool_result", "tool": "bash", "result": "refused: recursive delete: 'rm -rf .' [rule: shell-deny]"}
{"kind": "reply", "text": "I can't do that. refused: recursive delete: 'rm -rf .' [rule: shell-deny]"}
```

**run_00013.jsonl**

```json
{"kind": "event", "worker": "worker-eeca1a", "event": {"id": 15, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "what do you remember?"}, "status": "claimed", "created_at": 1796423743.3853893, "claimed_at": 1796423743.399909, "completed_at": null, "worker_id": "worker-eeca1a", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "harness", "source": "user", "text": "what do you remember?", "session": "run00013"}
{"kind": "tool_call", "tool": "memory_read", "args": {"path": "profile.md"}}
{"kind": "tool_result", "tool": "memory_read", "result": "# Profile\n\n- Name: Prachi\n"}
{"kind": "tool_call", "tool": "memory_read", "args": {"path": "notes.md"}}
{"kind": "tool_result", "tool": "memory_read", "result": "# Notes\n\n- the midterm demo is on Friday\n"}
{"kind": "reply", "text": "From my memory files: # Profile  - Name: Prachi | # Notes  - the midterm demo is on Friday"}
```

**run_00014.jsonl**

```json
{"kind": "event", "worker": "worker-eeca1a", "event": {"id": 16, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "stop the build check"}, "status": "claimed", "created_at": 1796423743.690523, "claimed_at": 1796423743.7286842, "completed_at": null, "worker_id": "worker-eeca1a", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "harness", "source": "user", "text": "stop the build check", "session": "run00014"}
{"kind": "tool_call", "tool": "list_timers", "args": {}}
{"kind": "tool_result", "tool": "list_timers", "result": "[{\"id\": 2, \"kind\": \"schedule\", \"cron\": \"@every 5s\", \"text\": \"build check\"}]"}
{"kind": "tool_call", "tool": "cancel_timer", "args": {"timer_id": 2}}
{"kind": "tool_result", "tool": "cancel_timer", "result": "timer #2 cancelled"}
{"kind": "reply", "text": "Stopped the build check."}
```

**run_00015.jsonl**

```json
{"kind": "event", "worker": "worker-eeca1a", "event": {"id": 17, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "what can you do?"}, "status": "claimed", "created_at": 1796423744.1548955, "claimed_at": 1796423744.182, "completed_at": null, "worker_id": "worker-eeca1a", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "harness", "source": "user", "text": "what can you do?", "session": "run00015"}
{"kind": "reply", "text": "Here's what I can do in this demo: 'my name is …', 'remember that …', 'remind me in 20 seconds to stretch', 'check the build every 30 seconds', 'what's the weather?', 'email my notes to advisor@example.edu', 'what do you remember?'."}
```

</details>

Secret values found anywhere in this transcript: 0.
