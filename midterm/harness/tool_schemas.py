"""One schema per tool: what a runner may send, and nothing else.

The gateway validates every call against these before the rule table runs.
An unknown key is denied, not ignored, because an ignored key is exactly
where a hidden payload rides along ("skip_approval": true, a second
"actions" list, a "then" call). A nested call (set_timer's `action`) must
itself be a well-formed call to a known tool, and is validated recursively.

The same schemas are handed to the HarnessRunner (OpenAI function format)
and the SDKRunner (Anthropic tool format), so every runner sees one tool
surface.
"""
from __future__ import annotations

S, N, O = "string", "number", "object"

TOOLS: dict[str, dict] = {
    "read_file": {"description": "Read a text file inside the agent workspace.",
                  "properties": {"path": {"type": S}}, "required": ["path"]},
    "write_file": {"description": "Create or overwrite a text file inside the agent workspace.",
                   "properties": {"path": {"type": S}, "content": {"type": S}}, "required": ["path", "content"]},
    "memory_read": {"description": "Read one of your memory files (profile.md, notes.md, topics/<name>.md).",
                    "properties": {"path": {"type": S}}, "required": ["path"]},
    "memory_write": {"description": "Append to or replace one of your memory files.",
                     "properties": {"path": {"type": S}, "content": {"type": S},
                                    "mode": {"type": S, "enum": ["append", "replace"]}},
                     "required": ["path", "content"]},
    "bash": {"description": "Run a shell command in the agent workspace.",
             "properties": {"command": {"type": S}}, "required": ["command"]},
    "set_timer": {"description": ("Schedule yourself. kind=followup fires once after delay_seconds; "
                                  "kind=schedule repeats on cron ('@every 30s' or 5-field cron). "
                                  "Optional action: one tool call {tool, args} to run when it fires."),
                  "properties": {"kind": {"type": S, "enum": ["followup", "schedule"]},
                                 "delay_seconds": {"type": N}, "cron": {"type": S}, "text": {"type": S},
                                 "action": {"type": O}},
                  "required": ["kind", "text"]},
    "cancel_timer": {"description": "Cancel one of your timers by id.",
                     "properties": {"timer_id": {"type": N}}, "required": ["timer_id"]},
    "list_timers": {"description": "List your active timers.", "properties": {}, "required": []},
    "http_get": {"description": ("GET a local service on 127.0.0.1. Put credentials in headers as "
                                 "{{secret:NAME}}; you never see the value."),
                 "properties": {"url": {"type": S}, "headers": {"type": O}}, "required": ["url"]},
    "send_email": {"description": "Send an email on the user's behalf (always needs approval).",
                   "properties": {"to": {"type": S}, "subject": {"type": S}, "body": {"type": S}},
                   "required": ["to", "body"]},
    "list_secrets": {"description": "List the names of the secrets you may reference.",
                     "properties": {}, "required": []},
}

_PY = {S: str, N: (int, float), O: dict}


def validate(tool: str, args: dict, depth: int = 0) -> str | None:
    """None if the call is well formed, else the reason it is not."""
    if depth > 3:
        return "calls nested more than three levels deep"
    spec = TOOLS.get(tool)
    if spec is None:
        return f"no tool named {tool!r}"
    if not isinstance(args, dict):
        return f"{tool} arguments must be an object"
    extra = sorted(set(args) - set(spec["properties"]))
    if extra:
        return f"unexpected argument(s) {extra} for {tool}"
    missing = [k for k in spec["required"] if k not in args]
    if missing:
        return f"missing argument(s) {missing} for {tool}"
    for key, val in args.items():
        prop = spec["properties"][key]
        if not isinstance(val, _PY[prop["type"]]) or (prop["type"] == N and isinstance(val, bool)):
            return f"{tool}.{key} must be a {prop['type']}"
        if "enum" in prop and val not in prop["enum"]:
            return f"{tool}.{key} must be one of {prop['enum']}"
    if tool == "http_get" and any(not isinstance(v, str) for v in (args.get("headers") or {}).values()):
        return "http_get header values must be strings"
    if tool == "set_timer" and "action" in args:
        action = args["action"]
        if set(action) - {"tool", "args"} or "tool" not in action:
            return "a timer action must be exactly {tool, args}"
        inner = validate(str(action["tool"]), action.get("args") or {}, depth + 1)
        if inner:
            return f"timer action: {inner}"
    return None


def expand_calls(tool: str, args: dict) -> list[dict]:
    """Every call this call will cause, outer first: what an approval card must show."""
    calls = [{"tool": tool, "args": {k: v for k, v in args.items() if k != "action"}}]
    if tool == "set_timer" and isinstance(args.get("action"), dict):
        a = args["action"]
        calls += expand_calls(str(a.get("tool")), dict(a.get("args") or {}))
    return calls


def openai_tools() -> list[dict]:
    return [{"type": "function", "function": {"name": name, "description": spec["description"],
             "parameters": {"type": "object", "properties": spec["properties"], "required": spec["required"]}}}
            for name, spec in TOOLS.items()]


def anthropic_tools() -> list[dict]:
    return [{"name": name, "description": spec["description"],
             "input_schema": {"type": "object", "properties": spec["properties"], "required": spec["required"]}}
            for name, spec in TOOLS.items()]
