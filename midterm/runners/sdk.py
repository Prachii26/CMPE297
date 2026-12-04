"""SDKRunner: Claude through the Anthropic Python SDK, behind the Runner interface.

Built and tested against a fake client; not required to run. Turn it on with

    .\.venv\Scripts\python.exe -m pip install anthropic
    $env:ANTHROPIC_API_KEY = "<your key>"      # or `ant auth login`
    .\.venv\Scripts\python.exe run.py --runner sdk

Why a manual tool loop instead of the SDK's tool runner: an ask-tier call
parks the run (the harness's deferred tool call). The conversation has to be
saved to the database mid-turn and resumed later, from a different inbox
event and possibly after a restart. The loop below keeps every message as
plain JSON so the parked state survives on the `runs` row.

Every tool call goes through ctx.call_tool, the same gateway the other two
runners use, with the same schemas (harness/tool_schemas.py, Anthropic
format). Defaults: claude-opus-5-5 at effort medium (that model's default is
medium; set explicitly), server-side refusal fallbacks on, and a refusal
stop reason is reported instead of read as an answer. MID_SDK_MODEL
overrides the model.
"""
from __future__ import annotations

import os

from harness import secrets_store, tool_schemas
from runners.base import RunContext, RunResult

MODEL = os.environ.get("MID_SDK_MODEL", "claude-opus-5-5")
MAX_TURNS = 10
TOOLS = tool_schemas.anthropic_tools()


def _dump(block) -> dict:
    """SDK content blocks -> plain dicts we can store and send back unchanged."""
    if isinstance(block, dict):
        return block
    return block.model_dump(exclude_none=True)


class SDKRunner:
    name = "sdk"

    def __init__(self, client=None, model: str | None = None) -> None:
        self._client = client
        self.model = model or MODEL

    def client(self):
        if self._client is None:
            try:
                import anthropic                     # optional: not a midterm dependency
            except ImportError as exc:
                raise RuntimeError("SDKRunner needs `pip install anthropic`") from exc
            self._client = anthropic.Anthropic()     # reads ANTHROPIC_API_KEY or an `ant auth login` profile
        return self._client

    # ------------------------------------------------------------ prompts
    def _system(self, ctx: RunContext) -> str:
        memory = "\n\n".join(f"### {k}\n{v.strip()}" for k, v in sorted(ctx.memory.items()))
        return ("You are an always-on personal agent running inside a local harness on the user's laptop. "
                "Use tools for anything that touches memory, timers, files, local services or email. "
                "Put credentials only in http_get headers as {{secret:NAME}}; you never see secret values. "
                "Some tools need the user's approval; if a call is refused, explain why briefly.\n"
                f"Secret names you may reference: {', '.join(secrets_store.names())}\n\n"
                f"Your memory files (agent/memory/):\n{memory}")

    def _user(self, ctx: RunContext) -> str:
        p, src = ctx.payload, ctx.event.get("source")
        if src == "timer":
            text = f"[timer #{p.get('timer_id')} fired] {p.get('text', '')}"
            if p.get("action"):
                text += f"\nRun this action now: {p['action']}"
            return text
        if src == "webhook":
            return f"[webhook {p.get('name', 'webhook')}] {p.get('data') or {}}"
        return ctx.text

    # --------------------------------------------------------------- runs
    def run(self, ctx: RunContext) -> RunResult:
        ctx.log("run_start", runner=self.name, model=self.model, source=ctx.event.get("source"), text=ctx.text)
        system = self._system(ctx)
        messages = [{"role": "user", "content": self._user(ctx)}]
        return self._loop(ctx, system, messages)

    def resume(self, ctx: RunContext, state: dict, decision: str) -> RunResult:
        """Answer the parked tool_use through the gateway (which checks the approval hash), then continue."""
        system, messages = state["system"], state["messages"]
        results, pending = state["results"], state["pending"]
        out = ctx.call_tool(state["tool"], state["args"])
        results.append({"type": "tool_result", "tool_use_id": pending[0]["id"], "content": out})
        self._run_tools(ctx, system, messages, pending[1:], results)
        return self._loop(ctx, system, messages)

    def _loop(self, ctx: RunContext, system: str, messages: list[dict]) -> RunResult:
        client = self.client()
        for _ in range(MAX_TURNS):
            response = client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=system,
                tools=TOOLS,
                messages=messages,
                output_config={"effort": "medium"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
            content = [_dump(b) for b in response.content]
            if response.stop_reason == "refusal":
                ctx.send("The model declined this request.")
                return RunResult()
            messages.append({"role": "assistant", "content": content})     # thinking blocks sent back unchanged
            if response.stop_reason == "pause_turn":
                continue
            tool_uses = [b for b in content if b.get("type") == "tool_use"]
            if not tool_uses:
                text = "".join(b.get("text", "") for b in content if b.get("type") == "text").strip()
                ctx.send(text or "(no reply)")
                return RunResult()
            self._run_tools(ctx, system, messages, tool_uses, [])
        ctx.send("(stopped after the turn limit without a final answer)")
        return RunResult()

    def _run_tools(self, ctx: RunContext, system: str, messages: list[dict], blocks: list[dict],
                   results: list[dict]) -> None:
        for i, block in enumerate(blocks):
            # what a parked run needs to pick up exactly here
            ctx.resume_hint = {"system": system, "messages": messages, "results": results, "pending": blocks[i:]}
            out = ctx.call_tool(block["name"], dict(block.get("input") or {}))    # Deferred propagates
            results.append({"type": "tool_result", "tool_use_id": block["id"], "content": out})
        if blocks or results:
            messages.append({"role": "user", "content": results})          # all results in one user message
