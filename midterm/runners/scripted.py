"""ScriptedRunner: the default runner. Deterministic, offline, free.

It stands in for a model by matching the incoming event against a table of
canned behaviours, in order, first match wins. Each behaviour does what a
model would do for that request: call tools through `ctx.call_tool` (so the
permission layer sees every call) and queue a reply with `ctx.send`.

The behaviour table grows as each primitive lands; every primitive has at
least one behaviour here that exercises it, so the whole system demos with
no API key.
"""
from __future__ import annotations

import re
from typing import Callable

from runners.base import RunContext, RunResult

Behaviour = Callable[[RunContext, re.Match], RunResult | None]


class ScriptedRunner:
    name = "scripted"

    def __init__(self) -> None:
        self.behaviours: list[tuple[re.Pattern, Behaviour]] = [
            (re.compile(r"^\s*ping\s*$", re.I), self._ping),
            (re.compile(r"^\s*(hi|hello|hey)\b", re.I), self._hello),
        ]

    # ------------------------------------------------------------ entry
    def run(self, ctx: RunContext) -> RunResult:
        source = ctx.event.get("source")
        ctx.log("run_start", runner=self.name, source=source, text=ctx.text)
        if source == "webhook":
            return self._webhook(ctx)
        for pattern, behaviour in self.behaviours:
            match = pattern.search(ctx.text)
            if match:
                result = behaviour(ctx, match)
                return result or RunResult()
        return self._fallback(ctx)

    # ------------------------------------------------------- behaviours
    def _ping(self, ctx: RunContext, m: re.Match) -> RunResult:
        ctx.send("pong")
        return RunResult()

    def _hello(self, ctx: RunContext, m: re.Match) -> RunResult:
        ctx.send("Hello. I'm the scripted runner: no model, no network. Try 'ping'.")
        return RunResult()

    def _webhook(self, ctx: RunContext) -> RunResult:
        name = ctx.payload.get("name", "webhook")
        ctx.send(f"Webhook '{name}' received.")
        return RunResult()

    def _fallback(self, ctx: RunContext) -> RunResult:
        ctx.send(f"Received: {ctx.text!r}. (scripted runner: no behaviour matched)")
        return RunResult()
