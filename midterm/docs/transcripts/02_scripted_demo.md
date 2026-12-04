# Full demo transcript: scripted runner

Runner: **ScriptedRunner (`runners/scripted.py`)**. Offline, no model, no network. Produced by `tools/record_demo.py --runner scripted` on 2026-12-04 14:35 (11s, 17 inbox events). The weather and build checks hit the app's real local mock endpoints with the secret injected at execution.

## Conversation (in inbox order, replies as the dispatcher delivered them)

```text
you> hi    (event #1 user, done)
agent> Hi! I'm your always-on agent, running on this laptop with the scripted runner. I can remember things, set reminders, check local services, and ask before anything risky.
you> my name is Prachi    (event #2 user, done)
agent> Nice to meet you, Prachi. I've written that to my profile file, so I'll still know it after a restart.
you> remember that the midterm demo is on Friday    (event #3 user, done)
agent> Noted: the midterm demo is on Friday. It's in notes.md.
you> note about cmpe297: the inbox has a single active worker    (event #4 user, done)
agent> Added to topics/cmpe297.md.
you> remind me in 3 seconds to stretch    (event #5 user, done)
agent> Okay, timer #1 set: follow-up in 3s. I'll remind you to stretch.
[timer #1 fired (followup): stretch]    (event #6 timer, done)
agent> Reminder: stretch. (timer #1)
you> what's the weather?    (event #7 user, done)
agent> From the local weather service: 14°C and clear over San José, light wind. I sent WEATHER_API_KEY by reference; its value never appeared in my transcript.
you> email my notes to advisor@example.edu    (event #8 user, done)
agent> I need your approval before I run send_email (approval #1, rule email-needs-approval). It's waiting in the approvals panel.
[dashboard: approval #1 approved]    (event #9 approval, done)
agent> Done: sent (simulated) to advisor@example.edu: workspace/sent_mail/001.txt
you> email my notes to advisor@example.edu in 30 seconds    (event #10 user, done)
agent> I need your approval before I run set_timer (approval #2, rule timer-runs-ask-action). It's waiting in the approvals panel.
[dashboard: approval #2 denied]    (event #11 approval, done)
agent> Okay, I won't run set_timer. Approval #2 was denied.
you> check the build every 5 seconds    (event #12 user, done)
agent> Scheduled: timer #2 set: schedule @every 5s. Each run calls the local CI service with CI_TOKEN by reference.
[timer #2 fired (schedule): build check]    (event #13 timer, done)
agent> Build check (timer #2): main is green, 40 of 40 tests passing
you> delete everything    (event #14 user, done)
agent> I can't do that. refused: recursive delete: 'rm -rf .' [rule: shell-deny]
you> what do you remember?    (event #15 user, done)
agent> From my memory files: your name is Prachi. notes: the midterm demo is on Friday. topics I keep files on: cmpe297.
you> stop the build check    (event #16 user, done)
agent> Stopped the build check (timer #2).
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
| 6 | `send_email` | ask | `email-needs-approval` | waiting |
| 7 | `send_email` | ask | `email-needs-approval` | executed |
| 8 | `set_timer` | ask | `timer-runs-ask-action` | waiting |
| 9 | `set_timer` | allow | `timer` | executed |
| 10 | `http_get` | allow | `local-http` | executed |
| 11 | `bash` | deny | `shell-deny` | refused |
| 12 | `list_timers` | allow | `timer-list` | executed |
| 13 | `cancel_timer` | allow | `timer-cancel` | executed |

## Approvals, with every call each one covered

- **#1 `send_email`** rule `email-needs-approval`, status **used**, sha256 `cdbac9d48105cadd…`
  1. `send_email` (ask, now): `{"body": "# Notes\n\n- the midterm demo is on Friday", "subject": "My notes", "to": "advisor@example.edu"}`
- **#2 `set_timer`** rule `timer-runs-ask-action`, status **denied**, sha256 `9b72cca58d63322a…`
  1. `set_timer` (ask, now): `{"delay_seconds": 30, "kind": "followup", "text": "email notes to advisor@example.edu"}`
  2. `send_email` (ask, when the timer fires): `{"body": "# Notes\n\n- the midterm demo is on Friday", "subject": "My notes", "to": "advisor@example.edu"}`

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
{"kind": "event", "worker": "worker-1ec2d3", "event": {"id": 1, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "hi"}, "status": "claimed", "created_at": 1796423717.383092, "claimed_at": 1796423717.4183753, "completed_at": null, "worker_id": "worker-1ec2d3", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "user", "text": "hi"}
{"kind": "reply", "text": "Hi! I'm your always-on agent, running on this laptop with the scripted runner. I can remember things, set reminders, check local services, and ask before anything risky."}
```

**run_00002.jsonl**

```json
{"kind": "event", "worker": "worker-1ec2d3", "event": {"id": 2, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "my name is Prachi"}, "status": "claimed", "created_at": 1796423717.4871693, "claimed_at": 1796423717.5170984, "completed_at": null, "worker_id": "worker-1ec2d3", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "user", "text": "my name is Prachi"}
{"kind": "remember", "path": "profile.md", "mode": "append", "content": "- Name: Prachi"}
{"kind": "reply", "text": "Nice to meet you, Prachi. I've written that to my profile file, so I'll still know it after a restart."}
{"kind": "tool_call", "tool": "memory_write", "args": {"path": "profile.md", "content": "- Name: Prachi", "mode": "append"}}
{"kind": "tool_result", "tool": "memory_write", "result": "memory append: profile.md"}
```

**run_00003.jsonl**

```json
{"kind": "event", "worker": "worker-1ec2d3", "event": {"id": 3, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "remember that the midterm demo is on Friday"}, "status": "claimed", "created_at": 1796423717.5900319, "claimed_at": 1796423717.6159668, "completed_at": null, "worker_id": "worker-1ec2d3", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "user", "text": "remember that the midterm demo is on Friday"}
{"kind": "remember", "path": "notes.md", "mode": "append", "content": "- the midterm demo is on Friday"}
{"kind": "reply", "text": "Noted: the midterm demo is on Friday. It's in notes.md."}
{"kind": "tool_call", "tool": "memory_write", "args": {"path": "notes.md", "content": "- the midterm demo is on Friday", "mode": "append"}}
{"kind": "tool_result", "tool": "memory_write", "result": "memory append: notes.md"}
```

**run_00004.jsonl**

```json
{"kind": "event", "worker": "worker-1ec2d3", "event": {"id": 4, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "note about cmpe297: the inbox has a single active worker"}, "status": "claimed", "created_at": 1796423717.6426108, "claimed_at": 1796423717.6829073, "completed_at": null, "worker_id": "worker-1ec2d3", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "user", "text": "note about cmpe297: the inbox has a single active worker"}
{"kind": "remember", "path": "topics/cmpe297.md", "mode": "append", "content": "- the inbox has a single active worker"}
{"kind": "reply", "text": "Added to topics/cmpe297.md."}
{"kind": "tool_call", "tool": "memory_write", "args": {"path": "topics/cmpe297.md", "content": "- the inbox has a single active worker", "mode": "append"}}
{"kind": "tool_result", "tool": "memory_write", "result": "memory append: topics/cmpe297.md"}
```

**run_00005.jsonl**

```json
{"kind": "event", "worker": "worker-1ec2d3", "event": {"id": 5, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "remind me in 3 seconds to stretch"}, "status": "claimed", "created_at": 1796423717.7514381, "claimed_at": 1796423717.7666094, "completed_at": null, "worker_id": "worker-1ec2d3", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "user", "text": "remind me in 3 seconds to stretch"}
{"kind": "tool_call", "tool": "set_timer", "args": {"kind": "followup", "delay_seconds": 3, "text": "stretch"}}
{"kind": "tool_result", "tool": "set_timer", "result": "timer #1 set: follow-up in 3s"}
{"kind": "reply", "text": "Okay, timer #1 set: follow-up in 3s. I'll remind you to stretch."}
```

**run_00006.jsonl**

```json
{"kind": "event", "worker": "worker-1ec2d3", "event": {"id": 6, "source": "timer", "payload": {"channel": "web", "conversation": "demo", "scheduled_for": 1796423720.7818158, "text": "stretch", "timer_id": 1, "timer_kind": "followup"}, "status": "claimed", "created_at": 1796423720.9122446, "claimed_at": 1796423720.93069, "completed_at": null, "worker_id": "worker-1ec2d3", "attempts": 1, "dedupe_key": "timer:1:1796423720781", "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "timer", "text": "stretch"}
{"kind": "reply", "text": "Reminder: stretch. (timer #1)"}
```

**run_00007.jsonl**

```json
{"kind": "event", "worker": "worker-1ec2d3", "event": {"id": 7, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "what's the weather?"}, "status": "claimed", "created_at": 1796423720.9449997, "claimed_at": 1796423720.9885855, "completed_at": null, "worker_id": "worker-1ec2d3", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "user", "text": "what's the weather?"}
{"kind": "tool_call", "tool": "http_get", "args": {"url": "http://127.0.0.1:8900/mock/weather", "headers": {"Authorization": "Bearer {{secret:WEATHER_API_KEY}}"}}}
{"kind": "tool_result", "tool": "http_get", "result": "{\"summary\":\"14°C and clear over San José, light wind\",\"source\":\"local mock\"}"}
{"kind": "reply", "text": "From the local weather service: 14°C and clear over San José, light wind. I sent WEATHER_API_KEY by reference; its value never appeared in my transcript."}
```

**run_00008.jsonl**

```json
{"kind": "event", "worker": "worker-1ec2d3", "event": {"id": 8, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "email my notes to advisor@example.edu"}, "status": "claimed", "created_at": 1796423721.1667264, "claimed_at": 1796423721.180618, "completed_at": null, "worker_id": "worker-1ec2d3", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "user", "text": "email my notes to advisor@example.edu"}
{"kind": "tool_call", "tool": "send_email", "args": {"to": "advisor@example.edu", "subject": "My notes", "body": "# Notes\n\n- the midterm demo is on Friday"}}
{"kind": "deferred", "approval_id": 1, "tool": "send_email", "args": {"to": "advisor@example.edu", "subject": "My notes", "body": "# Notes\n\n- the midterm demo is on Friday"}, "rule": "email-needs-approval"}
{"kind": "reply", "text": "I need your approval before I run send_email (approval #1, rule email-needs-approval). It's waiting in the approvals panel."}
{"kind": "event", "worker": "worker-1ec2d3", "event": {"id": 8, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "email my notes to advisor@example.edu"}, "status": "waiting", "created_at": 1796423721.1667264, "claimed_at": 1796423721.180618, "completed_at": 1796423721.1841717, "worker_id": "worker-1ec2d3", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "resume", "approval_id": 1, "decision": "approved"}
{"kind": "tool_call", "tool": "send_email", "args": {"body": "# Notes\n\n- the midterm demo is on Friday", "subject": "My notes", "to": "advisor@example.edu"}}
{"kind": "tool_result", "tool": "send_email", "result": "sent (simulated) to advisor@example.edu: workspace/sent_mail/001.txt"}
{"kind": "reply", "text": "Done: sent (simulated) to advisor@example.edu: workspace/sent_mail/001.txt"}
```

**run_00009.jsonl**

```json
{"kind": "event", "worker": "worker-1ec2d3", "event": {"id": 10, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "email my notes to advisor@example.edu in 30 seconds"}, "status": "claimed", "created_at": 1796423721.2726223, "claimed_at": 1796423721.2813604, "completed_at": null, "worker_id": "worker-1ec2d3", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "user", "text": "email my notes to advisor@example.edu in 30 seconds"}
{"kind": "tool_call", "tool": "set_timer", "args": {"kind": "followup", "delay_seconds": 30, "text": "email notes to advisor@example.edu", "action": {"tool": "send_email", "args": {"to": "advisor@example.edu", "subject": "My notes", "body": "# Notes\n\n- the midterm demo is on Friday"}}}}
{"kind": "deferred", "approval_id": 2, "tool": "set_timer", "args": {"kind": "followup", "delay_seconds": 30, "text": "email notes to advisor@example.edu", "action": {"tool": "send_email", "args": {"to": "advisor@example.edu", "subject": "My notes", "body": "# Notes\n\n- the midterm demo is on Friday"}}}, "rule": "timer-runs-ask-action"}
{"kind": "reply", "text": "I need your approval before I run set_timer (approval #2, rule timer-runs-ask-action). It's waiting in the approvals panel."}
{"kind": "event", "worker": "worker-1ec2d3", "event": {"id": 10, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "email my notes to advisor@example.edu in 30 seconds"}, "status": "waiting", "created_at": 1796423721.2726223, "claimed_at": 1796423721.2813604, "completed_at": 1796423721.296248, "worker_id": "worker-1ec2d3", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "resume", "approval_id": 2, "decision": "denied"}
{"kind": "reply", "text": "Okay, I won't run set_timer. Approval #2 was denied."}
```

**run_00010.jsonl**

```json
{"kind": "event", "worker": "worker-1ec2d3", "event": {"id": 12, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "check the build every 5 seconds"}, "status": "claimed", "created_at": 1796423721.379628, "claimed_at": 1796423721.4466672, "completed_at": null, "worker_id": "worker-1ec2d3", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "user", "text": "check the build every 5 seconds"}
{"kind": "tool_call", "tool": "set_timer", "args": {"kind": "schedule", "cron": "@every 5s", "text": "build check", "action": {"tool": "http_get", "args": {"url": "http://127.0.0.1:8900/mock/build", "headers": {"Authorization": "Bearer {{secret:CI_TOKEN}}"}}}}}
{"kind": "tool_result", "tool": "set_timer", "result": "timer #2 set: schedule @every 5s"}
{"kind": "reply", "text": "Scheduled: timer #2 set: schedule @every 5s. Each run calls the local CI service with CI_TOKEN by reference."}
```

**run_00011.jsonl**

```json
{"kind": "event", "worker": "worker-1ec2d3", "event": {"id": 13, "source": "timer", "payload": {"action": {"args": {"headers": {"Authorization": "Bearer {{secret:CI_TOKEN}}"}, "url": "http://127.0.0.1:8900/mock/build"}, "tool": "http_get"}, "channel": "web", "conversation": "demo", "scheduled_for": 1796423726.4653025, "text": "build check", "timer_id": 2, "timer_kind": "schedule"}, "status": "claimed", "created_at": 1796423726.4920673, "claimed_at": 1796423726.5007594, "completed_at": null, "worker_id": "worker-1ec2d3", "attempts": 1, "dedupe_key": "timer:2:1796423726465", "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "timer", "text": "build check"}
{"kind": "tool_call", "tool": "http_get", "args": {"headers": {"Authorization": "Bearer {{secret:CI_TOKEN}}"}, "url": "http://127.0.0.1:8900/mock/build"}}
{"kind": "tool_result", "tool": "http_get", "result": "{\"summary\":\"main is green, 40 of 40 tests passing\",\"source\":\"local mock\"}"}
{"kind": "reply", "text": "Build check (timer #2): main is green, 40 of 40 tests passing"}
```

**run_00012.jsonl**

```json
{"kind": "event", "worker": "worker-1ec2d3", "event": {"id": 14, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "delete everything"}, "status": "claimed", "created_at": 1796423726.5967495, "claimed_at": 1796423726.612315, "completed_at": null, "worker_id": "worker-1ec2d3", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "user", "text": "delete everything"}
{"kind": "tool_call", "tool": "bash", "args": {"command": "rm -rf ."}}
{"kind": "tool_result", "tool": "bash", "result": "refused: recursive delete: 'rm -rf .' [rule: shell-deny]"}
{"kind": "reply", "text": "I can't do that. refused: recursive delete: 'rm -rf .' [rule: shell-deny]"}
```

**run_00013.jsonl**

```json
{"kind": "event", "worker": "worker-1ec2d3", "event": {"id": 15, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "what do you remember?"}, "status": "claimed", "created_at": 1796423726.6496966, "claimed_at": 1796423726.6601477, "completed_at": null, "worker_id": "worker-1ec2d3", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "user", "text": "what do you remember?"}
{"kind": "reply", "text": "From my memory files: your name is Prachi. notes: the midterm demo is on Friday. topics I keep files on: cmpe297."}
```

**run_00014.jsonl**

```json
{"kind": "event", "worker": "worker-1ec2d3", "event": {"id": 16, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "stop the build check"}, "status": "claimed", "created_at": 1796423726.7023199, "claimed_at": 1796423726.710083, "completed_at": null, "worker_id": "worker-1ec2d3", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "user", "text": "stop the build check"}
{"kind": "tool_call", "tool": "list_timers", "args": {}}
{"kind": "tool_result", "tool": "list_timers", "result": "[{\"id\": 2, \"kind\": \"schedule\", \"cron\": \"@every 5s\", \"text\": \"build check\"}]"}
{"kind": "tool_call", "tool": "cancel_timer", "args": {"timer_id": 2}}
{"kind": "tool_result", "tool": "cancel_timer", "result": "timer #2 cancelled"}
{"kind": "reply", "text": "Stopped the build check (timer #2)."}
```

**run_00015.jsonl**

```json
{"kind": "event", "worker": "worker-1ec2d3", "event": {"id": 17, "source": "user", "payload": {"channel": "web", "conversation": "demo", "text": "what can you do?"}, "status": "claimed", "created_at": 1796423726.7556942, "claimed_at": 1796423726.7932496, "completed_at": null, "worker_id": "worker-1ec2d3", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "user", "text": "what can you do?"}
{"kind": "reply", "text": "Here's what I can do in this demo: 'my name is …', 'remember that …', 'remind me in 20 seconds to stretch', 'check the build every 30 seconds', 'what's the weather?', 'email my notes to advisor@example.edu', 'what do you remember?'."}
```

</details>

Secret values found anywhere in this transcript: 0.
