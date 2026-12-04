"""Approvals: one row per ask-tier call, bound to that exact call.

When the gateway hits an ask-tier tool it creates an approval row holding the
tool, the exact arguments shown to the user, the rule that matched, and a
SHA-256 hash of the tool name plus the canonical JSON of the arguments. The
run then parks (the guide's deferred tool call).

Approve or Deny writes an `approval` event into the inbox; that event wakes
the worker, which resumes the parked run. When the resumed run calls the
tool again, the gateway recomputes the hash from the arguments it is about
to execute and compares it to the stored one. If they differ, the call is
refused and the mismatch is logged: an approval approves one specific call,
not a tool name, and is consumed by that one call (status 'used').
"""
from __future__ import annotations

import hashlib
import json
import sqlite3

from harness import inbox
from harness.db import dumps, now, row_to_dict


def call_hash(tool: str, args: dict) -> str:
    canonical = json.dumps({"tool": tool, "args": args}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def create(conn: sqlite3.Connection, run_id: int, tool: str, args: dict, rule: str) -> int:
    """`calls` lists every call the approved call will cause (a timer's nested action
    included), with each one's own tier, and the dashboard card renders every entry.
    The hash covers the full arguments, nested calls and all, so nothing can be
    added after the card was shown."""
    from harness import permissions, tool_schemas
    calls = []
    for i, c in enumerate(tool_schemas.expand_calls(tool, args)):
        v = None if i == 0 else permissions.evaluate(c["tool"], c["args"])
        calls.append({**c, "tier": v.tier if v else "ask", "rule": v.rule if v else rule,
                      "when": "now" if i == 0 else "when the timer fires"})
    cur = conn.execute(
        "INSERT INTO approvals (run_id, tool, args, args_hash, rule, calls, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)",
        (run_id, tool, dumps(args), call_hash(tool, args), rule, dumps(calls), now()),
    )
    return cur.lastrowid


def get(conn: sqlite3.Connection, approval_id: int) -> dict | None:
    return row_to_dict(conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone())


def pending(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM approvals WHERE status = 'pending' ORDER BY id").fetchall()
    return [row_to_dict(r) for r in rows]


def recent(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    rows = conn.execute("SELECT * FROM approvals ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [row_to_dict(r) for r in rows]


def decide(conn: sqlite3.Connection, approval_id: int, decision: str) -> int | None:
    """Record the user's answer and wake the parked run through the inbox.
    Returns the id of the approval event, or None if it was already decided."""
    if decision not in ("approved", "denied"):
        raise ValueError("decision must be 'approved' or 'denied'")
    conn.execute("BEGIN IMMEDIATE")
    try:
        cur = conn.execute(
            "UPDATE approvals SET status = ?, decided_at = ? WHERE id = ? AND status = 'pending'",
            (decision, now(), approval_id),
        )
        if cur.rowcount == 0:
            conn.execute("ROLLBACK")
            return None
        row = conn.execute("SELECT run_id FROM approvals WHERE id = ?", (approval_id,)).fetchone()
        event_id = inbox.add_event(conn, "approval",
                                   {"approval_id": approval_id, "run_id": row["run_id"], "decision": decision},
                                   dedupe_key=f"approval:{approval_id}")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return event_id


def consume(conn: sqlite3.Connection, run_id: int, tool: str, args: dict) -> tuple[str, dict | None]:
    """Is there a decided approval for exactly this call in this run?

    Returns ('approved', row) and marks it used; ('denied', row); ('mismatch', row)
    if this run holds an approval for the tool whose hash does not match the
    arguments now being executed; or ('none', None)."""
    rows = conn.execute(
        "SELECT * FROM approvals WHERE run_id = ? AND tool = ? AND status IN ('approved', 'denied') ORDER BY id DESC",
        (run_id, tool),
    ).fetchall()
    if not rows:
        return "none", None
    h = call_hash(tool, args)
    for r in rows:
        if r["args_hash"] == h:
            if r["status"] == "approved":
                conn.execute("UPDATE approvals SET status = 'used' WHERE id = ? AND status = 'approved'", (r["id"],))
                return "approved", row_to_dict(r)
            return "denied", row_to_dict(r)
    approved = [r for r in rows if r["status"] == "approved"]
    if approved:
        return "mismatch", row_to_dict(approved[0])
    return "none", None
