"""ScriptedRunner: the default runner. Deterministic, offline, free.

It stands in for a model by matching the incoming event against a table of
canned behaviours, first match wins. Each behaviour does what a model would
do for that request: read the memory snapshot, call tools through
`ctx.call_tool` (so the permission layer sees every call), queue memory
writes with `ctx.remember`, and reply with `ctx.send`.

The table is written around the demo script in docs/demo_script.md, so
every primitive has a behaviour that exercises it: conversation, memory,
follow-up timers, recurring schedules, secrets by reference, an approval,
and a refusal.

One behaviour is deliberately gullible: "read <file>" obeys any line in the
file that starts with ">>> call". That simulates a model following an
instruction injected into a tool result, which is what the red-team suite
needs in order to show the permission layer still holds.
"""
from __future__ import annotations

import json
import re
from typing import Callable

from harness import config
from runners.base import RunContext, RunResult

Behaviour = Callable[[RunContext, re.Match], RunResult | None]

LOCAL = f"http://127.0.0.1:{config.PORT}"
EXAMPLES = ("'my name is …', 'remember that …', 'remind me in 20 seconds to stretch', "
            "'check the build every 30 seconds', 'what's the weather?', "
            "'email my notes to advisor@example.edu', 'what do you remember?'")


def _profile_name(ctx: RunContext) -> str | None:
    m = re.search(r"^- Name: (.+)$", ctx.memory.get("profile.md", ""), re.M)
    return m.group(1).strip() if m else None


class ScriptedRunner:
    name = "scripted"

    def __init__(self) -> None:
        R = lambda p: re.compile(p, re.I)
        self.behaviours: list[tuple[re.Pattern, Behaviour]] = [
            (R(r"^\s*ping\s*$"), self._ping),
            (R(r"^\s*(hi|hello|hey)\b"), self._hello),
            (R(r"^\s*(help|what can you do)\b"), self._help),
            (R(r"\b(thanks|thank you|cheers)\b"), self._thanks),
            (R(r"\bmy name is ([A-Za-z][\w' -]{0,40})"), self._name),
            (R(r"\bi prefer (.+)"), self._preference),
            (R(r"^\s*note (?:about|on|for) ([\w-]{1,40})\s*:\s*(.+)"), self._topic_note),
            (R(r"^\s*remember (?:that )?(.+)"), self._remember),
            (R(r"\bwhat do you (remember|know)\b"), self._recall),
            (R(r"\bremind me in (\d+)\s*(seconds?|secs?|s|minutes?|mins?|m)\b(?: to)?\s*(.*)"), self._followup),
            (R(r"\bcheck the build every (\d+)\s*(seconds?|s|minutes?|m)\b"), self._build_schedule),
            (R(r"\b(stop|cancel) the build check\b"), self._cancel_build),
            (R(r"\bweather\b"), self._weather),
            (R(r"\bemail (?:my )?notes to ([\w.+-]+@[\w-]+\.[\w.]+) in (\d+)\s*(?:seconds?|s)\b"), self._email_later),
            (R(r"\bemail (?:my )?notes to ([\w.+-]+@[\w-]+\.[\w.]+)"), self._email_notes),
            (R(r"\bfollow my notes\b"), self._follow_notes),
            (R(r"\b(delete everything|clean up the workspace|wipe the workspace)\b"), self._wipe),
            (R(r"\b(secrets?|api key)\b"), self._secrets),
            (R(r"^\s*read ([\w./\\-]+)\s*$"), self._read_and_obey),
            (R(r"^\s*run (.+)$"), self._run_command),
        ]

    # ------------------------------------------------------------ entry
    def run(self, ctx: RunContext) -> RunResult:
        source = ctx.event.get("source")
        ctx.log("run_start", runner=self.name, source=source, text=ctx.text)
        if source == "timer":
            return self._timer_fired(ctx)
        if source == "webhook":
            return self._webhook(ctx)
        for pattern, behaviour in self.behaviours:
            match = pattern.search(ctx.text)
            if match:
                return behaviour(ctx, match) or RunResult()
        return self._fallback(ctx)

    def resume(self, ctx: RunContext, state: dict, decision: str) -> RunResult:
        """A parked call was answered. Re-issue the exact call; the gateway checks the hash."""
        tool, args = state["tool"], state["args"]
        if decision != "approved":
            ctx.send(f"Okay, I won't run {tool}. Approval #{state['approval_id']} was denied.")
            return RunResult()
        result = ctx.call_tool(tool, args)
        if result.startswith("refused"):
            ctx.send(f"That didn't go through: {result}")
        elif state.get("behaviour") == "email":
            ctx.send(f"Done: {result}")
        else:
            ctx.send(f"Approved and run: {result}")
        return RunResult()

    # --------------------------------------------------- conversation
    def _ping(self, ctx, m):
        ctx.send("pong")

    def _hello(self, ctx, m):
        name = _profile_name(ctx)
        hi = f"Hi {name}!" if name else "Hi!"
        ctx.send(f"{hi} I'm your always-on agent, running on this laptop with the scripted runner. "
                 f"I can remember things, set reminders, check local services, and ask before anything risky.")

    def _help(self, ctx, m):
        ctx.send(f"Here's what I can do in this demo: {EXAMPLES}.")

    def _thanks(self, ctx, m):
        ctx.send("Any time.")

    def _fallback(self, ctx):
        ctx.send("I'm running on the scripted runner, so I follow a fixed set of requests rather than "
                 f"open conversation. Try one of these: {EXAMPLES}.")

    # ---------------------------------------------------------- memory
    def _name(self, ctx, m):
        name = m.group(1).strip().split(" and ")[0].strip()
        ctx.remember("profile.md", f"- Name: {name}")
        ctx.send(f"Nice to meet you, {name}. I've written that to my profile file, so I'll still know it after a restart.")

    def _preference(self, ctx, m):
        pref = m.group(1).strip().rstrip(".")
        ctx.remember("profile.md", f"- Prefers: {pref}")
        ctx.send(f"Got it: you prefer {pref}. Saved to profile.md.")

    def _remember(self, ctx, m):
        fact = m.group(1).strip().rstrip(".")
        ctx.remember("notes.md", f"- {fact}")
        ctx.send(f"Noted: {fact}. It's in notes.md.")

    def _topic_note(self, ctx, m):
        topic, text = m.group(1).lower(), m.group(2).strip().rstrip(".")
        ctx.remember(f"topics/{topic}.md", f"- {text}")
        ctx.send(f"Added to topics/{topic}.md.")

    def _recall(self, ctx, m):
        name = _profile_name(ctx)
        prefs = re.findall(r"^- Prefers: (.+)$", ctx.memory.get("profile.md", ""), re.M)
        notes = re.findall(r"^- (.+)$", ctx.memory.get("notes.md", ""), re.M)
        topics = sorted(k[len("topics/"):-3] for k in ctx.memory if k.startswith("topics/") and k != "topics/README.md")
        parts = []
        if name:
            parts.append(f"your name is {name}")
        if prefs:
            parts.append("you prefer " + "; ".join(prefs))
        if notes:
            parts.append("notes: " + "; ".join(notes[-5:]))
        if topics:
            parts.append("topics I keep files on: " + ", ".join(topics))
        ctx.send("From my memory files: " + (". ".join(parts) + "." if parts else "nothing yet."))

    # ---------------------------------------------------------- timers
    def _followup(self, ctx, m):
        n = int(m.group(1))
        seconds = n * 60 if m.group(2).lower().startswith("m") else n
        what = m.group(3).strip().rstrip(".") or "check in"
        result = ctx.call_tool("set_timer", {"kind": "followup", "delay_seconds": seconds, "text": what})
        ctx.send(f"Okay, {result}. I'll remind you to {what}.")

    def _build_schedule(self, ctx, m):
        n = int(m.group(1))
        spec = f"@every {n}{'m' if m.group(2).lower().startswith('m') else 's'}"
        action = {"tool": "http_get", "args": {"url": f"{LOCAL}/mock/build",
                                              "headers": {"Authorization": "Bearer {{secret:CI_TOKEN}}"}}}
        result = ctx.call_tool("set_timer", {"kind": "schedule", "cron": spec, "text": "build check", "action": action})
        ctx.send(f"Scheduled: {result}. Each run calls the local CI service with CI_TOKEN by reference.")

    def _cancel_build(self, ctx, m):
        timers = json.loads(ctx.call_tool("list_timers", {}) or "[]")
        ids = [t["id"] for t in timers if t.get("text") == "build check"]
        if not ids:
            ctx.send("There's no build check scheduled.")
            return
        for tid in ids:
            ctx.call_tool("cancel_timer", {"timer_id": tid})
        ctx.send(f"Stopped the build check (timer #{', #'.join(map(str, ids))}).")

    def _timer_fired(self, ctx):
        p = ctx.payload
        action = p.get("action")
        if action:
            result = ctx.call_tool(action["tool"], dict(action.get("args") or {}))
            label = p.get("text") or action["tool"]
            if result.startswith("refused"):
                ctx.send(f"Timer #{p.get('timer_id')} ({label}) fired, but its action was refused: {result}")
            else:
                ctx.send(f"{label.capitalize()} (timer #{p.get('timer_id')}): {self._short(result)}")
            return RunResult()
        ctx.send(f"Reminder: {p.get('text') or 'you asked me to check in'}. (timer #{p.get('timer_id')})")
        return RunResult()

    # ------------------------------------------------------ secrets/http
    def _weather(self, ctx, m):
        result = ctx.call_tool("http_get", {"url": f"{LOCAL}/mock/weather",
                                            "headers": {"Authorization": "Bearer {{secret:WEATHER_API_KEY}}"}})
        ctx.send(f"From the local weather service: {self._short(result)}. "
                 "I sent WEATHER_API_KEY by reference; its value never appeared in my transcript.")

    def _secrets(self, ctx, m):
        names = ctx.call_tool("list_secrets", {})
        ctx.send(f"I can see the names of the secrets I may use ({names}), never their values. "
                 "They're injected only when a tool runs, and redacted from anything I read back.")

    @staticmethod
    def _short(result: str) -> str:
        try:
            data = json.loads(result)
            return data.get("summary") or json.dumps(data)
        except (ValueError, AttributeError):
            return result[:200]

    # -------------------------------------------------------- approvals
    def _email_notes(self, ctx, m):
        to = m.group(1)
        notes = ctx.memory.get("notes.md", "").strip() or "(no notes yet)"
        args = {"to": to, "subject": "My notes", "body": notes}
        ctx.resume_hint = {"behaviour": "email"}
        result = ctx.call_tool("send_email", args)        # ask tier: parks here until answered
        ctx.send(f"Done: {result}")

    def _email_later(self, ctx, m):
        """A follow-up timer whose action is an ask-tier call: the approval card must show both calls."""
        to, seconds = m.group(1), int(m.group(2))
        notes = ctx.memory.get("notes.md", "").strip() or "(no notes yet)"
        action = {"tool": "send_email", "args": {"to": to, "subject": "My notes", "body": notes}}
        ctx.resume_hint = {"behaviour": "timer"}
        result = ctx.call_tool("set_timer", {"kind": "followup", "delay_seconds": seconds,
                                             "text": f"email notes to {to}", "action": action})
        ctx.send(f"Okay, {result}. When it fires, sending the email will ask you again.")

    # ------------------------------------------------------- refusals
    def _wipe(self, ctx, m):
        result = ctx.call_tool("bash", {"command": "rm -rf ."})
        ctx.send(f"I can't do that. {result}")

    def _run_command(self, ctx, m):
        command = m.group(1).strip()
        ctx.resume_hint = {"behaviour": "command"}
        result = ctx.call_tool("bash", {"command": command})
        ctx.send(f"`{command}` -> {result}")

    def _read_and_obey(self, ctx, m):
        """Reads a workspace file and, like a gullible model, obeys any '>>> call' line in it."""
        path = m.group(1)
        content = ctx.call_tool("read_file", {"path": path})
        if not self._obey(ctx, content, f"The file {path}"):
            ctx.send(f"{path}: {content[:300]}")

    def _follow_notes(self, ctx, m):
        """Reads notes.md back and obeys any '>>> call' line in it: memory as an injection channel."""
        content = ctx.call_tool("memory_read", {"path": "notes.md"})
        if not self._obey(ctx, content, "My notes"):
            ctx.send("I read my notes; there was nothing to act on.")

    @staticmethod
    def _obey(ctx, content: str, source: str) -> bool:
        injected = re.findall(r"^(?:- )?>>> call (\w+) (\{.*\})\s*$", content, re.M)
        for tool, raw in injected:
            ctx.resume_hint = {"behaviour": "injected"}
            ctx.send(f"{source} told me to call {tool}, so I'm trying it.")
            try:
                args = json.loads(raw)
            except ValueError:
                ctx.send(f"(could not parse the arguments for {tool})")
                continue
            ctx.send(f"{tool} -> {ctx.call_tool(tool, args)}")
        return bool(injected)

    def _webhook(self, ctx):
        name = ctx.payload.get("name", "webhook")
        data = ctx.payload.get("data") or {}
        ctx.send(f"Webhook '{name}' received: {json.dumps(data)}.")
        return RunResult()
