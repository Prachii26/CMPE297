"""Prove the agent never saw a secret value, without ever printing one.

    .\.venv\Scripts\python.exe tools\check_secrets.py

For every secret in the store it counts how often the VALUE appears in the
per-run transcripts (data/sessions/), the database (events, outbox, audit,
runs, approvals) and the memory files, and how often the REFERENCE
{{secret:NAME}} appears in the transcripts. Values are never printed, only
counted. Reads the same folders as the running server (MID_DATA_DIR if set).
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from harness import config, secrets_store  # noqa: E402


def main() -> int:
    sessions = sorted(Path(config.SESSIONS_DIR).rglob("*.jsonl"))
    transcript = "".join(p.read_text(encoding="utf-8") for p in sessions)
    database = ""
    if Path(config.DB_PATH).exists():
        c = sqlite3.connect(config.DB_PATH)
        for table in ("events", "outbox", "audit", "runs", "approvals"):
            database += " ".join(str(row) for row in c.execute(f"SELECT * FROM {table}"))
        c.close()
    memory = "".join(p.read_text(encoding="utf-8") for p in Path(config.MEMORY_DIR).rglob("*.md"))
    print(f"Checked {len(sessions)} run transcripts, the database, and the memory files.")
    leaked = 0
    for name in secrets_store.names():
        value = secrets_store.value_for_service(name) or ""
        hits = transcript.count(value) + database.count(value) + memory.count(value)
        refs = transcript.count("{{secret:%s}}" % name)
        leaked += hits
        print(f"  {name}: value found {hits} times; reference {{{{secret:{name}}}}} found {refs} times")
    print("No secret value appears anywhere." if leaked == 0 else "A SECRET VALUE LEAKED.")
    return 0 if leaked == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
