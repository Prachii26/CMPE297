"""FastAPI app: the HTTP handler that writes events, plus read endpoints.

`POST /api/events` is the one HTTP handler that writes into the inbox.
It acknowledges immediately (the guide: handlers should answer fast and
leave the real work to the run) and returns the new event id.

The app also owns the background loops for this process. In stage 1 that
is the worker; the scheduler and dispatcher join it as they land.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from harness import config, db, inbox, outbox
from harness.worker import Worker
from runners import make_runner


class EventIn(BaseModel):
    source: Literal["user", "webhook"] = "user"
    text: str = ""
    channel: Literal["web", "console"] = "web"
    conversation: str = Field(default="web", max_length=64)
    name: str | None = None                 # webhook name
    data: dict | None = None                # webhook body
    dedupe_key: str | None = Field(default=None, max_length=128)


def create_app(db_path: Path | None = None, runner_name: str | None = None,
               start_loops: bool = True, sessions_dir: Path | None = None) -> FastAPI:
    db.init(db_path)
    state: dict = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if start_loops:
            runner = make_runner(runner_name or config.RUNNER)
            state["worker"] = Worker(runner, db_path=db_path, sessions_dir=sessions_dir).start()
            state["runner"] = runner.name
        yield
        for key in ("worker",):
            if key in state:
                state[key].stop()

    app = FastAPI(title="always-on agent harness", lifespan=lifespan)

    def conn():
        return db.connect(db_path)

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
        if event_id is None:
            return {"status": "duplicate", "event_id": None}
        return {"status": "queued", "event_id": event_id}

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

    @app.get("/api/conversation/{conversation}")
    def get_conversation(conversation: str, after_id: int = 0):
        # Stage 1: no dispatcher yet, so channels read pending rows too and
        # acknowledge them themselves (POST .../ack). The dispatcher replaces this.
        c = conn()
        try:
            return outbox.for_conversation(c, conversation, after_id, statuses=("pending", "delivered"))
        finally:
            c.close()

    @app.post("/api/outbox/{outbox_id}/ack")
    def ack(outbox_id: int):
        c = conn()
        try:
            row = c.execute("SELECT id FROM outbox WHERE id = ?", (outbox_id,)).fetchone()
            if row is None:
                raise HTTPException(404, "no such outbox message")
            outbox.mark(c, outbox_id, "delivered")
        finally:
            c.close()
        return {"status": "delivered"}

    @app.get("/api/health")
    def health():
        return {"ok": True, "runner": state.get("runner"), "worker": getattr(state.get("worker"), "worker_id", None)}

    @app.get("/", response_class=HTMLResponse)
    def index():
        return "<h1>always-on agent harness</h1><p>The dashboard arrives in a later stage. API: /api/inbox, /api/outbox.</p>"

    return app
