# Stage 1 transcript: event in, reply out

Runner: **ScriptedRunner** (offline, no model). Produced by a real run: `run.py` serving on 127.0.0.1:8900,
three messages sent with `run.py console --say ...`, and one webhook posted twice with the same dedupe key.

## Console

```text
you> ping
agent> pong
you> hello there
agent> Hello. I'm the scripted runner: no model, no network. Try 'ping'.
you> what can you do?
agent> Received: 'what can you do?'. (scripted runner: no behaviour matched)
```

## Webhook, sent twice with dedupe_key build-42

```text
{"status":"queued","event_id":4}
{"status":"duplicate","event_id":null}
```

## Per-run JSONL (data/sessions/)

### run_00001.jsonl

```json
{"kind": "event", "event": {"id": 1, "source": "user", "payload": {"channel": "console", "conversation": "console-4176", "text": "ping"}, "status": "claimed", "created_at": 1796420245.5524218, "claimed_at": 1796420245.6691904, "completed_at": null, "worker_id": "worker-4cdbc6", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "user", "text": "ping"}
{"kind": "reply", "text": "pong"}
```

### run_00002.jsonl

```json
{"kind": "event", "event": {"id": 2, "source": "user", "payload": {"channel": "console", "conversation": "console-23544", "text": "hello there"}, "status": "claimed", "created_at": 1796420246.6895306, "claimed_at": 1796420246.7361364, "completed_at": null, "worker_id": "worker-4cdbc6", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "user", "text": "hello there"}
{"kind": "reply", "text": "Hello. I'm the scripted runner: no model, no network. Try 'ping'."}
```

### run_00003.jsonl

```json
{"kind": "event", "event": {"id": 3, "source": "user", "payload": {"channel": "console", "conversation": "console-19140", "text": "what can you do?"}, "status": "claimed", "created_at": 1796420247.8216836, "claimed_at": 1796420248.0708256, "completed_at": null, "worker_id": "worker-4cdbc6", "attempts": 1, "dedupe_key": null, "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "user", "text": "what can you do?"}
{"kind": "reply", "text": "Received: 'what can you do?'. (scripted runner: no behaviour matched)"}
```

### run_00004.jsonl

```json
{"kind": "event", "event": {"id": 4, "source": "webhook", "payload": {"channel": "web", "conversation": "web", "data": {"status": "green"}, "name": "nightly-build", "text": ""}, "status": "claimed", "created_at": 1796420249.050058, "claimed_at": 1796420249.1331935, "completed_at": null, "worker_id": "worker-4cdbc6", "attempts": 1, "dedupe_key": "build-42", "error": null}}
{"kind": "run_start", "runner": "scripted", "source": "webhook", "text": ""}
{"kind": "reply", "text": "Webhook 'nightly-build' received."}
```
