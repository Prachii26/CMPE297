"""NEW in the midterm: the bridge between my stage 15 loop and the harness.  # [MID]

main.py's run_tool() asks this module first. While a HarnessRunner run is
active, every tool call the loop makes goes to that run's ctx.call_tool,
which is the midterm gateway (rule table, approvals, lease check, grants,
redaction). Stage 15's own executors (tools.py, its stage 12 permissions,
its sandbox) are never reached from inside the midterm.

TOOLS is the midterm tool surface in OpenAI function format, the same
schemas the ScriptedRunner's calls are validated against and the SDKRunner
receives in Anthropic format.
"""
from __future__ import annotations

import json                                                        # [MID]
import os
import threading

from harness import tool_schemas                                   # [MID]

TOOLS = tool_schemas.openai_tools()                                # [MID]

_local = threading.local()                                         # [MID] one active run per thread


def activate(call_tool) -> None:                                   # [MID]
    _local.call_tool = call_tool


def deactivate() -> None:                                          # [MID]
    _local.call_tool = None


def active() -> bool:                                              # [MID]
    return getattr(_local, "call_tool", None) is not None


def call_tool(name: str, args: dict) -> str:                       # [MID]
    return _local.call_tool(name, args)


def scripted() -> bool:                                            # [MID] offline unless HARNESS_SCRIPTED=0
    return os.environ.get("HARNESS_SCRIPTED", "1") == "1"


def make_scripted_client():                                        # [MID]
    from scripted_client import ScriptedClient                     # [MID]
    return ScriptedClient()                                        # [MID]


# [MID] Live mode: stage 16's idea, a fallback route of free models tried in order, first
# [MID] success wins. Wrapped around the OpenAI client so stage 15's run_loop is unchanged.
LIVE_ROUTE = [m.strip() for m in os.environ.get(                   # [MID]
    "MID_LIVE_MODELS", "google/gemma-4-26b-a4b-it:free,nvidia/nemotron-3.5-lightning:free").split(",") if m.strip()]
SERVED: list[str] = []                                             # [MID] which model answered each call


class FallbackClient:                                              # [MID]
    def __init__(self, client, route=None):                        # [MID]
        self._client, self.route = client, list(route or LIVE_ROUTE)  # [MID]
        self.chat = type("C", (), {"completions": type("CC", (), {"create": self.create})()})()  # [MID]

    def create(self, model=None, **kwargs):                        # [MID] `model` from run_loop is ignored
        last = None                                                # [MID]
        for name in self.route:                                    # [MID]
            try:                                                   # [MID]
                resp = self._client.chat.completions.create(model=name, **kwargs)  # [MID]
                if not getattr(resp, "choices", None):             # [MID] HTTP 200 with no choices = failure
                    last = RuntimeError(f"{name} returned no choices: {getattr(resp, 'error', '')}")  # [MID]
                    continue                                       # [MID]
                SERVED.append(name)                                # [MID]
                log = os.environ.get("MID_SERVED_LOG")             # [MID] persist it: an in-memory list dies with the process
                if log:                                            # [MID]
                    with open(log, "a", encoding="utf-8") as f:    # [MID]
                        f.write(json.dumps({"model": name, "response_model": getattr(resp, "model", None),  # [MID]
                                            "id": getattr(resp, "id", None)}) + "\n")  # [MID]
                return resp                                        # [MID]
            except Exception as exc:                               # [MID] rate limit / outage / no tools: next
                last = exc                                         # [MID]
        raise last                                                 # [MID] every model failed
