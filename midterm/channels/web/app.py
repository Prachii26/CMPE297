"""FastAPI app: the HTTP handler that writes events, the dashboard, and the
background loops for this process.

  POST /api/events                 the one HTTP handler that writes user and webhook events
  POST /api/approvals/{id}         Approve / Deny; writes an `approval` event that resumes the run
  GET  /api/state                  everything the dashboard shows, in one call (polled every second)
  GET  /api/conversation/{conv}    delivered replies for one conversation (the console polls this)
  GET  /mock/weather, /mock/build  local stand-ins for outside services; they check a bearer
                                   token against the secrets store, so secret injection is real
  GET  /                           the dashboard

Startup runs four loops in this process: the worker (inbox), the scheduler
(timers), the dispatcher (outbox), and nothing else. Everything binds to
127.0.0.1 only.
"""
from __future__ import annotations

import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from harness import approvals, config, db, inbox, outbox, secrets_store, timers
from harness.dispatcher import Dispatcher
from harness.memory import MemoryStore
from harness.timers import Scheduler
from harness.worker import Worker
from runners import make_runner

STATIC = Path(__file__).parent / "static"


class EventIn(BaseModel):
    source: Literal["user", "webhook"] = "user"
    text: str = Field(default="", max_length=4000)
    channel: Literal["web", "console"] = "web"
    conversation: str = Field(default="web", max_length=64)
    name: str | None = None
    data: dict | None = None
    dedupe_key: str | None = Field(default=None, max_length=128)


class Decision(BaseModel):
    decision: Literal["approved", "denied"]


def create_app(db_path: Path | None = None, runner_name: str | None = None, start_loops: bool = True,
               sessions_dir: Path | None = None, memory_dir: Path | None = None,
               dispatcher_pace: float | None = None) -> FastAPI:
    db.init(db_path)
    secrets_store.ensure_demo_secrets()
    memory = MemoryStore(Path(memory_dir or config.MEMORY_DIR))
    memory.ensure()
    Path(config.WORKSPACE_DIR).mkdir(parents=True, exist_ok=True)
    state: dict = {"started_at": time.time()}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if start_loops:
            runner = make_runner(runner_name or config.RUNNER)
            state["runner"] = runner.name
            state["worker"] = Worker(runner, db_path=db_path, sessions_dir=sessions_dir, memory_dir=memory_dir).start()
            state["scheduler"] = Scheduler(db_path=db_path).start()
            kw = {"pace": dispatcher_pace} if dispatcher_pace is not None else {}
            state["dispatcher"] = Dispatcher(db_path=db_path, **kw).start()
        yield
        for key in ("worker", "scheduler", "dispatcher"):
            if key in state:
                state[key].stop()

    app = FastAPI(title="always-on agent harness", lifespan=lifespan)

    def conn():
        return db.connect(db_path)

    # ------------------------------------------------------ the writer
    @app.post("/api/events")
    def post_event(ev: EventIn):
        payload = {"text": ev.text, "channel": ev.channel, "conversation": ev.conversation}
        if ev.source == "webhook":
            payload.update({"name": ev.name or "webhook", "data": ev.data or {}})
        c = conn()
        try:
            event_id = inbox.add_event(c, ev.source, payload, dedupe_key=ev.dedupe_key)
        finally:
            c.close()
        return {"status": "duplicate" if event_id is None else "queued", "event_id": event_id}

    # ------------------------------------------------------- approvals
    @app.post("/api/approvals/{approval_id}")
    def decide(approval_id: int, body: Decision):
        c = conn()
        try:
            if approvals.get(c, approval_id) is None:
                raise HTTPException(404, "no such approval")
            event_id = approvals.decide(c, approval_id, body.decision)
        finally:
            c.close()
        if event_id is None:
            raise HTTPException(409, "already decided")
        return {"status": body.decision, "event_id": event_id}

    # ----------------------------------------------------------- reads
    @app.get("/api/state")
    def get_state(conversation: str = "web"):
        c = conn()
        try:
            return {
                "now": time.time(),
                "runner": state.get("runner"),
                "worker": getattr(state.get("worker"), "worker_id", None),
                "conversation": _conversation(c, conversation),
                "inbox": inbox.list_events(c, 25),
                "timers": timers.list_timers(c),
                "outbox": outbox.list_outbox(c, 25),
                "approvals": approvals.recent(c, 10),
                "audit": [db.row_to_dict(r) for r in c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 15")],
                "memory": memory.snapshot(),
                "secrets": secrets_store.names(),
            }
        finally:
            c.close()

    @app.get("/api/conversation/{conversation}")
    def get_conversation(conversation: str, after_id: int = 0):
        c = conn()
        try:
            return outbox.for_conversation(c, conversation, after_id)
        finally:
            c.close()

    @app.get("/api/inbox")
    def get_inbox(limit: int = 50):
        c = conn()
        try:
            return inbox.list_events(c, limit)
        finally:
            c.close()

    @app.get("/api/outbox")
    def get_outbox(limit: int = 50):
        c = conn()
        try:
            return outbox.list_outbox(c, limit)
        finally:
            c.close()

    @app.get("/api/health")
    def health():
        return {"ok": True, "runner": state.get("runner"), "worker": getattr(state.get("worker"), "worker_id", None)}

    # --------------------------------------------- local mock services
    def _bearer_ok(authorization: str | None, secret_name: str) -> bool:
        expected = secrets_store.value_for_service(secret_name)
        return bool(expected) and authorization == f"Bearer {expected}"

    @app.get("/mock/weather")
    def mock_weather(authorization: str | None = Header(default=None)):
        if not _bearer_ok(authorization, "WEATHER_API_KEY"):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return {"summary": "14°C and clear over San José, light wind", "source": "local mock"}

    @app.get("/mock/build")
    def mock_build(authorization: str | None = Header(default=None)):
        if not _bearer_ok(authorization, "CI_TOKEN"):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        n = int(time.time() // 30)
        return {"summary": "main is green, 40 of 40 tests passing" if n % 3 else "main is red: 1 failing test in test_dispatcher.py",
                "source": "local mock"}

    # -------------------------------------------------------- the page
    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    return app


def _conversation(c, conversation: str) -> list[dict]:
    """User messages and delivered replies for one conversation, in time order."""
    rows = c.execute(
        "SELECT id, payload, created_at FROM events WHERE source = 'user' ORDER BY id DESC LIMIT 60").fetchall()
    msgs = []
    for r in rows:
        p = db.row_to_dict(r)["payload"]
        if p.get("conversation") == conversation:
            msgs.append({"role": "user", "text": p.get("text", ""), "at": r["created_at"]})
    for r in c.execute("SELECT body, sent_at FROM outbox WHERE conversation = ? AND status = 'delivered' "
                       "ORDER BY id DESC LIMIT 60", (conversation,)).fetchall():
        msgs.append({"role": "agent", "text": r["body"], "at": r["sent_at"]})
    return sorted(msgs, key=lambda m: m["at"] or 0)[-40:]
