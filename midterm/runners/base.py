"""The Runner interface: the one seam between the always-on harness and
whatever agent loop does the thinking.

The harness owns the five primitives (inbox, timers, memory, permissions,
outbox). A runner owns only the loop: given one claimed event and a
RunContext, decide what to say and which tools to call. Every tool call a
runner makes goes through `ctx.call_tool`, which hands it to the harness's
ToolGateway (harness/tools.py), so the permission layer sees every call no
matter which runner is active.

Three implementations:
  runners/scripted.py   ScriptedRunner  deterministic, offline, the default
  runners/harness/      HarnessRunner   my assignment2 stage 15 loop
  runners/sdk.py        SDKRunner       the Anthropic SDK, needs a key

A runner that parks on an approval is resumed with `resume(ctx, state,
decision)`. `state` is whatever the runner put in `ctx.resume_hint` before
the ask-tier call, plus the approval id and the exact call that parked.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol


@dataclass
class RunContext:
    """What a run can see and do. Built fresh by the worker for each event."""

    event: dict                                   # the event being answered (payload parsed)
    run_id: int
    tool_handler: Callable[[str, dict], str]      # the harness's permission-checked gateway
    replies: list[str] = field(default_factory=list)
    transcript: list[dict] = field(default_factory=list)
    memory: dict[str, str] = field(default_factory=dict)          # snapshot of agent/memory/ at run start
    memory_writes: list[tuple[str, str, str]] = field(default_factory=list)
    resume_hint: dict | None = None
    gateway: Any = None

    @property
    def payload(self) -> dict:
        return self.event.get("payload") or {}

    @property
    def text(self) -> str:
        return str(self.payload.get("text", ""))

    def log(self, kind: str, **data) -> None:
        self.transcript.append({"kind": kind, **data})

    def call_tool(self, name: str, args: dict) -> str:
        self.log("tool_call", tool=name, args=args)
        result = self.tool_handler(name, args)
        self.log("tool_result", tool=name, result=result)
        return result

    def send(self, text: str) -> None:
        """Queue a reply. The worker writes these to the outbox when the run commits."""
        self.replies.append(text)
        self.log("reply", text=text)

    def remember(self, path: str, content: str, mode: str = "append") -> None:
        """Queue a memory write. Written back through memory_write when the run commits."""
        self.memory_writes.append((path, content, mode))
        self.log("remember", path=path, mode=mode, content=content)


@dataclass
class RunResult:
    status: str = "done"            # 'done' or 'waiting' (parked on an approval)
    state: dict | None = None


class Runner(Protocol):
    name: str

    def run(self, ctx: RunContext) -> RunResult: ...

    def resume(self, ctx: RunContext, state: dict, decision: str) -> RunResult: ...


def describe(transcript: list[dict]) -> str:
    lines = []
    for step in transcript:
        data = {k: v for k, v in step.items() if k != "kind"}
        lines.append(f"[{step['kind']}] {json.dumps(data, ensure_ascii=False)}")
    return "\n".join(lines)
