"""LLM access for the agents: OpenRouter's free tier, or a deterministic offline stand-in.

The offline stand-in is the default whenever OPENROUTER_API_KEY is missing or
DATAPACT_OFFLINE=1. It does not imitate a language model. Each agent has a
deterministic code path (template explanations, rules parsed out of the
retrieved passages) and uses it when `llm.offline` is true. So the whole
project runs, and the tests pass, with no key and no network.

Model choice. The free lineup on OpenRouter changes from week to week, so no
model id is hard-coded. `pick_models()` reads the live /models list, keeps the
models that are free (":free" suffix, zero prompt price) and that list "tools"
among their supported parameters, and ranks them by size. Size is the
parameter count in the id when it has one (e.g. 70b, 235b), otherwise context
length as a weak proxy. That is a rough stand-in for "strongest", and the
README says so. If the first model fails, the next one is tried.

Every call returns the model OpenRouter actually served (the "model" field of
the response), and every agent output records it.

Privacy: the only things sent are the public data dictionary text, column
names and summary statistics of the public Adult table. No user data.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
API = "https://openrouter.ai/api/v1"
OFFLINE_ID = "offline-deterministic-v1"


@dataclass
class LLMResult:
    arguments: dict | None          # parsed tool-call arguments (or JSON content)
    text: str
    served_model: str
    provider: str
    seconds: float
    error: str = ""


@dataclass
class OfflineLLM:
    offline: bool = True
    provider: str = "offline"
    model: str = OFFLINE_ID
    calls: list = field(default_factory=list)

    def info(self) -> dict:
        return {"provider": self.provider, "model": self.model, "served_models": [OFFLINE_ID]}


def _get(url: str, key: str | None = None, timeout: int = 30) -> dict:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"} if key else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _size(m: dict) -> float:
    nums = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)b(?![a-z])", m["id"].lower())]
    if nums:
        return max(nums)
    return (m.get("context_length") or 0) / 1e5


def pick_models(key: str | None = None, limit: int = 6, record: bool = False) -> list[dict]:
    """Rank the free tool-calling models. With record=True (the live evaluations), also save the ranking to
    results/llm_models.json. The app and ad-hoc runs leave that committed record alone."""
    data = _get(f"{API}/models", key).get("data", [])
    free = []
    for m in data:
        price = m.get("pricing", {}) or {}
        is_free = m["id"].endswith(":free") or (str(price.get("prompt")) == "0" and str(price.get("completion")) == "0")
        if is_free and "tools" in (m.get("supported_parameters") or []):
            free.append(m)
    free.sort(key=lambda m: (-_size(m), -(m.get("context_length") or 0)))
    picked = [{"id": m["id"], "size_hint": _size(m), "context_length": m.get("context_length"),
               "tool_choice": "tool_choice" in (m.get("supported_parameters") or [])} for m in free[:limit]]
    if record:
        out = ROOT / "results" / "llm_models.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps({"checked": time.strftime("%Y-%m-%dT%H:%M:%S"), "free_tool_models": len(free),
                                   "ranked": picked}, indent=2), encoding="utf-8")
    return picked


class OpenRouterLLM:
    offline = False
    provider = "openrouter"

    def __init__(self, key: str, model: str | None = None, record_models: bool = False):
        self.key = key
        self.candidates = [{"id": model, "tool_choice": True}] if model else pick_models(key, record=record_models)
        if not self.candidates:
            raise RuntimeError("no free tool-calling model is listed on OpenRouter right now")
        self.model = self.candidates[0]["id"]
        self.served: list[str] = []
        self.calls: list[dict] = []

    def info(self) -> dict:
        return {"provider": self.provider, "model": self.model, "served_models": sorted(set(self.served))}

    def _post(self, payload: dict, timeout: int = 120) -> dict:
        req = urllib.request.Request(f"{API}/chat/completions", data=json.dumps(payload).encode("utf-8"),
                                     headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json",
                                              "X-Title": "DataPact course project"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def call_tool(self, system: str, user: str, tool: dict, max_tokens: int = 4000) -> LLMResult:
        """Ask for exactly one call of `tool`; fall back to JSON in the message body if the model ignores tools."""
        errors = []
        for cand in self.candidates:
            for attempt in range(2):
                payload = {"model": cand["id"], "temperature": 0, "max_tokens": max_tokens,
                           "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                           "tools": [{"type": "function", "function": tool}]}
                if cand.get("tool_choice", True):
                    payload["tool_choice"] = {"type": "function", "function": {"name": tool["name"]}}
                t0 = time.time()
                try:
                    resp = self._post(payload)
                except urllib.error.HTTPError as e:
                    body = e.read().decode("utf-8", "ignore")[:300]
                    errors.append(f"{cand['id']}: HTTP {e.code} {body}")
                    if e.code == 429 and attempt == 0:
                        time.sleep(8)
                        continue
                    if e.code == 400 and "tool_choice" in payload and attempt == 0:
                        cand["tool_choice"] = False
                        continue
                    break
                except Exception as e:  # network, timeout
                    errors.append(f"{cand['id']}: {type(e).__name__} {e}")
                    break
                if "error" in resp:
                    errors.append(f"{cand['id']}: {str(resp['error'])[:300]}")
                    break
                msg = (resp.get("choices") or [{}])[0].get("message", {}) or {}
                served = resp.get("model", cand["id"])
                args = None
                for tc in msg.get("tool_calls") or []:
                    try:
                        args = json.loads(tc["function"]["arguments"])
                        break
                    except Exception:
                        pass
                text = msg.get("content") or ""
                if args is None and text:
                    m = re.search(r"\{.*\}", text, re.S)
                    if m:
                        try:
                            args = json.loads(m.group(0))
                        except Exception:
                            pass
                rec = LLMResult(args, text, served, self.provider, round(time.time() - t0, 1),
                                "" if args is not None else "no parsable tool call")
                self.served.append(served)
                self.model = cand["id"]
                self.calls.append({"tool": tool["name"], "served_model": served, "seconds": rec.seconds,
                                   "ok": args is not None})
                if args is not None:
                    return rec
                errors.append(f"{cand['id']}: answered without a parsable tool call")
                break
        return LLMResult(None, "", self.model, self.provider, 0.0, " | ".join(errors)[-1500:])


def check_key(key: str) -> str:
    """'' when OpenRouter accepts the key, otherwise the reason it was refused."""
    try:
        _get(f"{API}/key", key, timeout=15)
        return ""
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode("utf-8")).get("error", {}).get("message", "")
        except Exception:
            msg = ""
        return f"HTTP {e.code} {msg}".strip()
    except Exception as e:
        return f"{type(e).__name__}: {e}"


def get_llm(prefer_online: bool = True, record_models: bool = False):
    """OpenRouter when a key is set, accepted, and DATAPACT_OFFLINE is not 1; otherwise the offline stand-in.

    A refused key (expired, revoked) falls back to offline and the reason is kept in `provider`,
    so every output that records the LLM also records why it ran offline."""
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not prefer_online or not key or os.environ.get("DATAPACT_OFFLINE") == "1":
        return OfflineLLM()
    problem = check_key(key)
    if problem:
        llm = OfflineLLM()
        llm.provider = f"offline (OpenRouter key refused: {problem})"
        return llm
    try:
        return OpenRouterLLM(key, record_models=record_models)
    except Exception as e:  # listing failed: stay usable offline, and say so
        llm = OfflineLLM()
        llm.provider = f"offline (OpenRouter unavailable: {type(e).__name__})"
        return llm
