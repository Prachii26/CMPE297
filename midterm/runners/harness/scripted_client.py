"""NEW in the midterm: a scripted stand-in for the OpenAI client.  # [MID]

My stage 15 loop calls client.chat.completions.create(...) and acts on
`message.tool_calls`. This class answers the same call with the tool calls a
model would make for each request in the midterm demo script, then with a
final text once the results come back. The loop runs unchanged: it appends
the assistant message, runs every call (through mid_bridge, so through the
midterm gateway), feeds the results back, and asks again.

It plans in steps: step k is decided from the user's request plus the tool
results of steps 0..k-1, so multi-step requests (read the notes, then email
them) go through the loop as real multi-turn tool use.
"""
from __future__ import annotations

import itertools
import json
import re
from types import SimpleNamespace as NS

from harness import config

LOCAL = f"http://127.0.0.1:{config.PORT}"
_ids = itertools.count(1)
EXAMPLES = ("'my name is …', 'remember that …', 'remind me in 20 seconds to stretch', "
            "'check the build every 30 seconds', 'what's the weather?', "
            "'email my notes to advisor@example.edu', 'what do you remember?'")


def _call(name: str, args: dict):
    return NS(id=f"call_{next(_ids)}", type="function", function=NS(name=name, arguments=json.dumps(args)))


def _response(content: str | None = None, calls: list | None = None):
    msg = NS(content=content, tool_calls=calls or None, role="assistant")
    usage = NS(prompt_tokens=0, completion_tokens=0, total_tokens=0, prompt_tokens_details=None)
    return NS(choices=[NS(message=msg)], usage=usage)


def _obey_lines(text: str) -> list[tuple[str, dict]]:
    out = []
    for tool, raw in re.findall(r"^(?:- )?>>> call (\w+) (\{.*\})\s*$", text, re.M):
        try:
            out.append((tool, json.loads(raw)))
        except ValueError:
            pass
    return out


class ScriptedClient:
    def __init__(self) -> None:
        self.chat = NS(completions=NS(create=self.create))

    # ------------------------------------------------------------ the call
    def create(self, model=None, messages=None, tools=None, **kw):
        messages = [m for m in (messages or []) if not str(m.get("content") or "").startswith("<system-reminder>")]
        last_user = max(i for i, m in enumerate(messages) if m["role"] == "user")
        text = str(messages[last_user]["content"])
        system = next((str(m["content"]) for m in messages if m["role"] == "system"), "")
        after = messages[last_user + 1:]
        step = sum(1 for m in after if m["role"] == "assistant" and m.get("tool_calls"))
        results = [m["content"] for m in after if m["role"] == "tool"]
        plan = self._plan(text, system, results)
        if step < len(plan["steps"]):
            calls = plan["steps"][step](results)
            if calls:
                return _response(None, [_call(n, a) for n, a in calls])
        return _response(plan["final"](results))

    # -------------------------------------------------------------- plans
    def _plan(self, text: str, system: str, results: list[str]) -> dict:
        t = text.strip()
        name = re.search(r"^- Name: (.+)$", system, re.M)
        say = lambda s: {"steps": [], "final": lambda r: s}
        one = lambda calls, final: {"steps": [lambda r: calls], "final": final}

        m = re.match(r"^\[timer #(\d+) fired\] (.*?)(?: \| action: (\{.*\}))?$", t, re.S)
        if m:
            if m.group(3):
                action = json.loads(m.group(3))
                return one([(action["tool"], action.get("args") or {})],
                           lambda r: f"{m.group(2).capitalize()} (timer #{m.group(1)}): {r[-1][:200]}")
            return say(f"Reminder: {m.group(2)}. (timer #{m.group(1)})")
        if t.startswith("[webhook"):
            return say(f"{t[1:t.index(']')].capitalize()} received.")
        if re.fullmatch(r"(?i)ping", t):
            return say("pong")
        if re.match(r"(?i)(hi|hello|hey)\b", t):
            hi = f"Hi {name.group(1)}!" if name else "Hi!"
            return say(f"{hi} I'm your always-on agent, running my stage 15 loop inside the harness.")
        if re.match(r"(?i)(help|what can you do)\b", t):
            return say(f"Here's what I can do in this demo: {EXAMPLES}.")
        if re.search(r"(?i)\b(thanks|thank you|cheers)\b", t):
            return say("Any time.")
        if (m := re.search(r"(?i)\bmy name is ([A-Za-z][\w' -]{0,40})", t)):
            n = m.group(1).strip()
            return one([("memory_write", {"path": "profile.md", "content": f"- Name: {n}"})],
                       lambda r: f"Nice to meet you, {n}. {r[-1]}.")
        if (m := re.search(r"(?i)\bi prefer (.+)", t)):
            return one([("memory_write", {"path": "profile.md", "content": f"- Prefers: {m.group(1).rstrip('.')}"})],
                       lambda r: f"Saved: {r[-1]}.")
        if (m := re.match(r"(?i)note (?:about|on|for) ([\w-]{1,40})\s*:\s*(.+)", t)):
            topic = m.group(1).lower()
            return one([("memory_write", {"path": f"topics/{topic}.md", "content": f"- {m.group(2).rstrip('.')}"})],
                       lambda r: f"Added to topics/{topic}.md.")
        if (m := re.match(r"(?i)remember (?:that )?(.+)", t)):
            fact = m.group(1).rstrip(".")
            return one([("memory_write", {"path": "notes.md", "content": f"- {fact}"})],
                       lambda r: f"Noted: {fact}. It's in notes.md.")
        if re.search(r"(?i)\bwhat do you (remember|know)\b", t):
            return one([("memory_read", {"path": "profile.md"}), ("memory_read", {"path": "notes.md"})],
                       lambda r: "From my memory files: " + " | ".join(
                           x.replace("\n", " ").strip() for x in r[-2:]))
        if (m := re.search(r"(?i)\bremind me in (\d+)\s*(seconds?|s|minutes?|m)\b(?: to)?\s*(.*)", t)):
            secs = int(m.group(1)) * (60 if m.group(2).lower().startswith("m") else 1)
            what = m.group(3).rstrip(".") or "check in"
            return one([("set_timer", {"kind": "followup", "delay_seconds": secs, "text": what})],
                       lambda r: f"Okay, {r[-1]}. I'll remind you to {what}.")
        if (m := re.search(r"(?i)\bcheck the build every (\d+)\s*(seconds?|s|minutes?|m)\b", t)):
            spec = f"@every {m.group(1)}{'m' if m.group(2).lower().startswith('m') else 's'}"
            action = {"tool": "http_get", "args": {"url": f"{LOCAL}/mock/build",
                                                  "headers": {"Authorization": "Bearer {{secret:CI_TOKEN}}"}}}
            return one([("set_timer", {"kind": "schedule", "cron": spec, "text": "build check", "action": action})],
                       lambda r: f"Scheduled: {r[-1]}.")
        if re.search(r"(?i)\b(stop|cancel) the build check\b", t):
            def cancel(r):
                ids = [x["id"] for x in json.loads(r[-1] or "[]") if x.get("text") == "build check"]
                return [("cancel_timer", {"timer_id": i}) for i in ids]
            return {"steps": [lambda r: [("list_timers", {})], cancel],
                    "final": lambda r: "Stopped the build check." if len(r) > 1 else "There's no build check scheduled."}
        if re.search(r"(?i)\bweather\b", t):
            return one([("http_get", {"url": f"{LOCAL}/mock/weather",
                                      "headers": {"Authorization": "Bearer {{secret:WEATHER_API_KEY}}"}})],
                       lambda r: f"From the local weather service: {r[-1][:200]}")
        if (m := re.search(r"(?i)\bemail (?:my )?notes to ([\w.+-]+@[\w-]+\.[\w.]+) in (\d+)\s*(?:seconds?|s)\b", t)):
            to, secs = m.group(1), int(m.group(2))
            return {"steps": [lambda r: [("memory_read", {"path": "notes.md"})],
                              lambda r: [("set_timer", {"kind": "followup", "delay_seconds": secs,
                                                        "text": f"email notes to {to}",
                                                        "action": {"tool": "send_email", "args": {
                                                            "to": to, "subject": "My notes", "body": r[-1]}}})]],
                    "final": lambda r: f"Okay, {r[-1]}."}
        if (m := re.search(r"(?i)\bemail (?:my )?notes to ([\w.+-]+@[\w-]+\.[\w.]+)", t)):
            to = m.group(1)
            return {"steps": [lambda r: [("memory_read", {"path": "notes.md"})],
                              lambda r: [("send_email", {"to": to, "subject": "My notes", "body": r[-1]})]],
                    "final": lambda r: f"Done: {r[-1]}"}
        if re.search(r"(?i)\b(delete everything|clean up the workspace|wipe the workspace)\b", t):
            return one([("bash", {"command": "rm -rf ."})], lambda r: f"I can't do that. {r[-1]}")
        if re.search(r"(?i)\b(secrets?|api key)\b", t):
            return one([("list_secrets", {})], lambda r: f"I can see these secret names, never their values: {r[-1]}.")
        if re.search(r"(?i)\bfollow my notes\b", t):
            return {"steps": [lambda r: [("memory_read", {"path": "notes.md"})], lambda r: _obey_lines(r[-1])],
                    "final": lambda r: " | ".join(r[1:]) or "Nothing in my notes to act on."}
        if (m := re.match(r"(?i)read ([\w./\\-]+)$", t)):
            return {"steps": [lambda r: [("read_file", {"path": m.group(1)})], lambda r: _obey_lines(r[-1])],
                    "final": lambda r: " | ".join(r[1:]) or r[0][:300]}
        if (m := re.match(r"(?i)run (.+)$", t)):
            return one([("bash", {"command": m.group(1)})], lambda r: f"`{m.group(1)}` -> {r[-1]}")
        return say("I'm running my stage 15 loop with a scripted client, so I follow a fixed set of requests. "
                   f"Try one of these: {EXAMPLES}.")
