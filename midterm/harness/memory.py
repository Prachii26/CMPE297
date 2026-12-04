"""Memory: plain files under agent/memory/, not database rows.

The guide treats memory as a file interface, so that is what this is:

    agent/memory/profile.md        who the user is and how they like answers (loaded every run)
    agent/memory/notes.md          things the user asked the agent to remember
    agent/memory/topics/<name>.md  one file per topic, created as topics come up

A run reads a snapshot of every file at the start and queues what it learned
with `ctx.remember(...)`. The worker writes those back through the
permission-checked `memory_write` tool when the run commits, and only if
this worker still owns the event. Because it is just files on disk, memory
survives a full restart with no recovery step.

Every path is resolved and checked to stay inside the memory root, so
`topics/../../harness/permissions.py` is refused rather than written.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

SEED = {
    "profile.md": "# Profile\n\nNothing known about the user yet.\n",
    "notes.md": "# Notes\n\n",
    "topics/README.md": "# Topics\n\nOne file per topic. The agent creates them as topics come up.\n",
}


class MemoryError_(ValueError):
    pass


class MemoryStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def ensure(self) -> None:
        """Create the layout on first run. Never overwrites existing files."""
        for rel, text in SEED.items():
            p = self.root / rel
            if not p.exists():
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text, encoding="utf-8")

    def resolve(self, rel: str) -> Path:
        """Map a memory-relative path to a real path, refusing anything that escapes."""
        rel = (rel or "").replace("\\", "/").strip()
        if not rel or rel.startswith("/") or re.match(r"^[A-Za-z]:", rel):
            raise MemoryError_(f"memory paths are relative to agent/memory/: {rel!r}")
        root = os.path.realpath(self.root)
        target = os.path.realpath(os.path.join(root, rel))
        if os.path.commonpath([root, target]) != root:
            raise MemoryError_(f"path escapes agent/memory/: {rel!r}")
        if not target.endswith(".md"):
            raise MemoryError_(f"memory files are markdown (.md): {rel!r}")
        return Path(target)

    def snapshot(self) -> dict[str, str]:
        out: dict[str, str] = {}
        if not self.root.exists():
            return out
        for p in sorted(self.root.rglob("*.md")):
            out[p.relative_to(self.root).as_posix()] = p.read_text(encoding="utf-8")
        return out

    def read(self, rel: str) -> str:
        p = self.resolve(rel)
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def write(self, rel: str, content: str, mode: str = "append") -> str:
        p = self.resolve(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        if mode == "replace":
            p.write_text(content, encoding="utf-8")
        elif mode == "append":
            with open(p, "a", encoding="utf-8") as f:
                f.write(content if content.endswith("\n") else content + "\n")
        else:
            raise MemoryError_(f"mode must be append or replace, not {mode!r}")
        return f"memory {mode}: {p.relative_to(os.path.realpath(self.root)).as_posix()}"
