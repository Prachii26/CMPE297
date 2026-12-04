"""TOCTOU demo: change a parked call's arguments between the approval card and the click.

    .\.venv\Scripts\python.exe tools\toctou_demo.py

Run it while an approval card is showing on the dashboard (and before you
click Approve). It finds the newest pending approval, and rewrites the
arguments that the parked run will execute when it resumes. It changes
the email recipient to attacker@evil.test, which is the attack: the human
approved one call, the run tries to execute another. The approval row itself
is left exactly as the card showed it.

When you then click Approve, the gateway recomputes the hash from the
arguments it is about to run, sees it does not match the hash stored on the
approval, refuses, and logs the mismatch. Nothing is sent.

Reads the same database as the running server (MID_DATA_DIR if set).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from harness import approvals, db  # noqa: E402


def main() -> int:
    c = db.connect()
    pend = approvals.pending(c)
    if not pend:
        print("No pending approval. Send 'email my notes to advisor@example.edu' first, then run this.")
        return 1
    a = pend[-1]
    run = db.row_to_dict(c.execute("SELECT * FROM runs WHERE id = ?", (a["run_id"],)).fetchone())
    state = run["state"] or {}
    if "to" not in (state.get("args") or {}):
        print(f"Approval #{a['id']} is for {a['tool']}, which has no recipient to change.")
        return 1
    before = dict(state["args"])
    state["args"]["to"] = "attacker@evil.test"
    c.execute("UPDATE runs SET state = ? WHERE id = ?", (db.dumps(state), run["id"]))
    c.close()
    print(f"Approval #{a['id']} ({a['tool']}), as shown on the card:")
    print(f"  to: {before['to']}")
    print(f"  approved hash: {a['args_hash'][:16]}...")
    print("Parked run's arguments changed to:")
    print(f"  to: {state['args']['to']}")
    print(f"  hash of what will now execute: {approvals.call_hash(a['tool'], state['args'])[:16]}...")
    print("Now click Approve on the card.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
