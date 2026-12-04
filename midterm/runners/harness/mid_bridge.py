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
    from scripted_client import ScriptedClient
    return ScriptedClient()
