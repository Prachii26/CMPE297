"""Paths and settings. Everything lives under the midterm folder; nothing
leaves the laptop. Environment variables override the defaults so tests
can point each run at its own temporary directory."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # midterm/
DATA_DIR = Path(os.environ.get("MID_DATA_DIR", ROOT / "data"))
DB_PATH = Path(os.environ.get("MID_DB_PATH", DATA_DIR / "agent.db"))
AGENT_DIR = Path(os.environ.get("MID_AGENT_DIR", ROOT / "agent"))
MEMORY_DIR = AGENT_DIR / "memory"
WORKSPACE_DIR = Path(os.environ.get("MID_WORKSPACE_DIR", AGENT_DIR / "workspace"))
SESSIONS_DIR = DATA_DIR / "sessions"
SECRETS_PATH = Path(os.environ.get("MID_SECRETS_PATH", DATA_DIR / "secrets.json"))   # outside workspace and memory

HOST = "127.0.0.1"                                       # never 0.0.0.0
PORT = int(os.environ.get("MID_PORT", "8900"))

INBOX_NAME = "main"          # one inbox per user, as the guide suggests starting with
LEASE_SECONDS = 10.0         # a worker must renew its lease within this window
WORKER_POLL_SECONDS = 0.25

RUNNER = os.environ.get("MID_RUNNER", "scripted")        # scripted | harness | sdk
