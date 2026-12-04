# Live attempt: HarnessRunner against a real model (failed, not retried)

**Outcome: the run stopped before any model answered.** OpenRouter rejected the request with
`401 - API key expired` for the stored `OPENROUTER_API_KEY`, on both models of the route
(`google/gemma-4-26b-a4b-it:free`, then `nvidia/nemotron-3.5-lightning:free`, both listed with tool
calling on OpenRouter's live `/models` endpoint the same day; stage 16's first model,
`liquid/lfm-2.5-2.6b:free`, had rotated out). The cause is outside the code: an expired credential.
Per the instructions this was one attempt; it was not retried. The worker handled the failure as
designed: the event was marked `failed` with the error, nothing was half-written, and the worker kept
running. The scripted client stays the documented default for the HarnessRunner.

To repeat it with a fresh key: `.\.venv\Scripts\python.exe -m pip install -r requirements-live.txt`,
set `OPENROUTER_API_KEY`, then `.\.venv\Scripts\python.exe tools\live_harness_demo.py`.

The raw record the script wrote follows.

---


Runner: **HarnessRunner** (my assignment2 stage 15 loop, `runners/harness/`) with `HARNESS_SCRIPTED=0`, calling OpenRouter. Produced by `tools/live_harness_demo.py` on 2026-12-04 14:33 in 6s.

- Route (stage 16's free-model fallback, tried in order): google/gemma-4-26b-a4b-it:free, nvidia/nemotron-3.5-lightning:free
- **Model(s) that served the calls:** none (0 model calls)
- Result: **FAILED: RuntimeError: Traceback (most recent call last):
  File "C:\Users\sarth\Desktop\297\CMPE297\midterm\harness\worker.py", line 135, in _execute
    result = call() or RunResult()
             ^^^^^^
  File "C:\Users\sarth\Desktop\297\CMPE297\midterm\harness\worker.py", line 107, in <lambda>
    self._execute(conn, event, ctx, lambda: self.runner.run(ctx), reply_event=event)
                                            ^^^^^^^^^^^^^^^^^^^^
  File "C:\Users\sarth\Desktop\297\CMPE297\midterm\runners\harness_runner.py", line 84, in run
    return self._continue(ctx, session_id, messages)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
openai.AuthenticationError: Error code: 401 - API key expired.
**

## Conversation

```text
you> remember that the midterm demo is on Friday
```

## Tool calls (audit table)

| tool | tier | rule | outcome | args |
|---|---|---|---|---|

## Approvals


## Timers


## Memory after the run

`notes.md`

```text
# Notes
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
```

Secret values found in this transcript: 0.
