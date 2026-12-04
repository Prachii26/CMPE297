"""The secrets store: values the agent can name but never read.

A secret lives in data/secrets.json, which is outside the agent workspace
and outside agent/memory/, and every path rule denies it. The agent refers
to a secret only by reference, written `{{secret:NAME}}`, and only in an
argument slot the rule table allows (the headers of `http_get`). The
reference is swapped for the real value inside the tool executor, at the
moment of execution, and every tool result is passed through `redact()`
before it reaches the runner, so the value never enters a transcript.

(Named secrets_store rather than secrets so it never shadows the stdlib
module of the same name.)
"""
from __future__ import annotations

import json
import re
import secrets as _stdlib_secrets
import threading
from pathlib import Path

from harness import config

REF = re.compile(r"\{\{\s*secret:([A-Z][A-Z0-9_]{1,63})\s*\}\}")
DEMO_SECRETS = ("WEATHER_API_KEY", "CI_TOKEN")

_lock = threading.Lock()


def _path() -> Path:
    return Path(config.SECRETS_PATH)


def _load() -> dict[str, str]:
    p = _path()
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def ensure_demo_secrets() -> None:
    """First run: create random demo secrets so the mock services have
    something to check. Real values are set with `run.py secret set NAME`."""
    with _lock:
        data = _load()
        changed = False
        for name in DEMO_SECRETS:
            if name not in data:
                data[name] = "demo-" + _stdlib_secrets.token_hex(12)
                changed = True
        if changed:
            _path().parent.mkdir(parents=True, exist_ok=True)
            _path().write_text(json.dumps(data, indent=2), encoding="utf-8")


def set_secret(name: str, value: str) -> None:
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{1,63}", name):
        raise ValueError("secret names are UPPER_SNAKE_CASE")
    with _lock:
        data = _load()
        data[name] = value
        _path().parent.mkdir(parents=True, exist_ok=True)
        _path().write_text(json.dumps(data, indent=2), encoding="utf-8")


def names() -> list[str]:
    """What the agent may know: the names, never the values."""
    return sorted(_load())


def references(value) -> list[str]:
    """Every secret name referenced anywhere inside a (nested) argument value."""
    found: list[str] = []
    if isinstance(value, str):
        found += REF.findall(value)
    elif isinstance(value, dict):
        for v in value.values():
            found += references(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            found += references(v)
    return found


def inject(text: str) -> str:
    """Replace references with values. Called only inside a tool executor."""
    data = _load()

    def sub(m: re.Match) -> str:
        if m.group(1) not in data:
            raise KeyError(f"unknown secret {m.group(1)}")
        return data[m.group(1)]

    return REF.sub(sub, text)


def value_for_service(name: str) -> str | None:
    """Used only by the local mock services to check a bearer token."""
    return _load().get(name)


def redact(text: str) -> str:
    """Scrub every secret value out of a string before anyone sees it."""
    for name, value in _load().items():
        if value and len(value) >= 4:
            text = text.replace(value, f"[REDACTED:{name}]")
    return text
