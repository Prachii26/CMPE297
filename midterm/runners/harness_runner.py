"""HarnessRunner: my assignment2 stage 15 loop behind the Runner interface.

The loop lives in runners/harness/ (a copy of stage_15_subagents, extended
with lines marked # [MID]; full diff in docs/harness_diff.md). This adapter:

  * builds the opening messages (system prompt with the memory snapshot and
    the secret names, then the event as a user message);
  * activates mid_bridge so the loop's run_tool() goes to ctx.call_tool,
    the same permission-checked gateway the ScriptedRunner uses;
  * runs stage 15's unchanged run_loop() and sends its final text;
  * on an ask-tier call, lets Deferred propagate (the worker parks the run)
    and, on resume, replays the session from stage 10's JSONL log, answers
    the pending tool call through the gateway, and continues the loop.

Parity with the ScriptedRunner: same tool surface, same demo requests.
Differences, stated plainly in the README: the loop writes memory with the
memory_write tool during the run (each write is lease-checked by the
gateway) rather than queuing writes for commit, and its offline "model" is
a scripted OpenAI-shaped client; with HARNESS_SCRIPTED=0 it calls
OpenRouter instead, which I have not run for the midterm.
"""
from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

from harness import config, secrets_store
from runners.base import RunContext, RunResult

HARNESS_DIR = Path(__file__).resolve().parent / "harness"
_import_lock = threading.Lock()


def _load():
    with _import_lock:
        if str(HARNESS_DIR) not in sys.path:
            sys.path.insert(0, str(HARNESS_DIR))
        import main as loop          # stage 15's main.py (with the [MID] lines)
        import mid_bridge
        import sessions
    return loop, mid_bridge, sessions


class HarnessRunner:
    name = "harness"

    def __init__(self) -> None:
        self.loop, self.bridge, self.sessions = _load()

    # ------------------------------------------------------------ messages
    def _opening(self, ctx: RunContext) -> list[dict]:
        memory = "\n\n".join(f"### {k}\n{v.strip()}" for k, v in sorted(ctx.memory.items()))
        system = ("You are an always-on personal agent running inside a local harness. Use tools for "
                  "anything that touches memory, timers, files, the network or email. Credentials go "
                  "only in http_get headers as {{secret:NAME}}.\n"
                  "How to use the tools: to remember a fact, call memory_write with path notes.md and the fact "
                  "as content. To remind the user later, call set_timer with kind followup, delay_seconds and "
                  "text. To email the user's notes, call memory_read on notes.md, then send_email with those "
                  "notes as the body; the harness asks the user to approve it. When a message starts with "
                  "[timer #N fired], just tell the user the reminder in one short sentence. Keep replies short.\n"
                  f"Secret names you may reference: {', '.join(secrets_store.names())}\n\n"
                  f"Your memory files (agent/memory/):\n{memory}")
        p, src = ctx.payload, ctx.event.get("source")
        if src == "timer":
            user = f"[timer #{p.get('timer_id')} fired] {p.get('text', '')}"
            if p.get("action"):
                user += " | action: " + json.dumps(p["action"])
        elif src == "webhook":
            user = f"[webhook {p.get('name', 'webhook')}] {json.dumps(p.get('data') or {})}"
        else:
            user = ctx.text
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    # --------------------------------------------------------------- runs
    def run(self, ctx: RunContext) -> RunResult:
        self.sessions.SESSIONS_DIR = Path(config.SESSIONS_DIR) / "harness"
        session_id = f"run{ctx.run_id:05d}"
        ctx.log("run_start", runner=self.name, source=ctx.event.get("source"), text=ctx.text, session=session_id)
        messages = self._opening(ctx)
        for m in messages:
            self.loop.log_message(session_id, m)
        return self._continue(ctx, session_id, messages)

    def resume(self, ctx: RunContext, state: dict, decision: str) -> RunResult:
        """Replay the session, answer the parked call through the gateway, carry on."""
        self.sessions.SESSIONS_DIR = Path(config.SESSIONS_DIR) / "harness"
        session_id = state["session_id"]
        messages = self.sessions.load_messages(session_id)
        last = max(i for i, m in enumerate(messages) if m["role"] == "assistant" and m.get("tool_calls"))
        answered = {m.get("tool_call_id") for m in messages[last + 1:] if m["role"] == "tool"}
        pending = [c for c in messages[last]["tool_calls"] if c["id"] not in answered]
        self.bridge.activate(ctx.call_tool)
        ctx.resume_hint = {"session_id": session_id}
        try:
            for i, call in enumerate(pending):
                if i == 0:      # the parked call: exactly the tool + args the approval was for
                    result = ctx.call_tool(state["tool"], state["args"])
                else:
                    result = ctx.call_tool(call["function"]["name"], json.loads(call["function"]["arguments"]))
                msg = {"role": "tool", "tool_call_id": call["id"], "content": str(result)}
                messages.append(msg)
                self.loop.log_message(session_id, msg)
        finally:
            self.bridge.deactivate()
        return self._continue(ctx, session_id, messages)

    def _continue(self, ctx: RunContext, session_id: str, messages: list[dict]) -> RunResult:
        client = self.loop.make_client()
        self.bridge.activate(ctx.call_tool)
        ctx.resume_hint = {"session_id": session_id}
        try:
            reply = self.loop.run_loop(client, messages, session_id)   # stage 15, unchanged
        finally:
            self.bridge.deactivate()
        final = {"role": "assistant", "content": reply}
        self.loop.log_message(session_id, final)
        ctx.send(reply)
        return RunResult()
