"""Console channel: a terminal chat that talks to the running harness.

It never touches the database. It writes through the same HTTP handler as
the dashboard (POST /api/events) and reads its own conversation's replies
back, so the console and the web page are two equal channels into one
inbox. Standard library only (urllib), so it needs nothing extra.

    .\.venv\Scripts\python.exe run.py console
    .\.venv\Scripts\python.exe run.py console --say "ping"
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

from harness import config


class ConsoleClient:
    def __init__(self, base: str | None = None, conversation: str | None = None) -> None:
        self.base = base or f"http://{config.HOST}:{config.PORT}"
        self.conversation = conversation or f"console-{os.getpid()}"
        self.last_id = 0

    def _req(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read() or b"null")

    def say(self, text: str) -> int:
        out = self._req("POST", "/api/events", {"source": "user", "text": text,
                                                 "channel": "console", "conversation": self.conversation})
        return out["event_id"]

    def replies(self, wait: float = 10.0, settle: float = 0.6) -> list[str]:
        """Collect replies for this conversation until none arrive for `settle` seconds."""
        got: list[str] = []
        deadline = time.time() + wait
        quiet_since = None
        while time.time() < deadline:
            rows = self._req("GET", f"/api/conversation/{self.conversation}?after_id={self.last_id}")
            for row in rows:
                self.last_id = max(self.last_id, row["id"])
                got.append(row["body"])
                if row["status"] != "delivered":
                    self._req("POST", f"/api/outbox/{row['id']}/ack")
            if rows:
                quiet_since = time.time()
            elif got and quiet_since and time.time() - quiet_since > settle:
                break
            time.sleep(0.2)
        return got


def main(argv: list[str]) -> int:
    client = ConsoleClient()
    try:
        client._req("GET", "/api/health")
    except (urllib.error.URLError, ConnectionError):
        print(f"The harness is not running on {client.base}. Start it first: .\\.venv\\Scripts\\python.exe run.py")
        return 1

    if "--say" in argv:
        text = argv[argv.index("--say") + 1]
        print(f"you> {text}")
        client.say(text)
        for body in client.replies():
            print(f"agent> {body}")
        return 0

    print(f"console channel, conversation {client.conversation}. Ctrl+C to quit.")
    while True:
        try:
            text = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not text:
            continue
        client.say(text)
        for body in client.replies():
            print(f"agent> {body}")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
