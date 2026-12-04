"""Every test gets its own temporary database, agent folder, workspace,
memory and secrets store. Nothing a test does touches midterm/data/,
midterm/agent/ or another test."""
from __future__ import annotations

import pytest

from harness import config, db, secrets_store


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    data = tmp_path / "data"
    agent = tmp_path / "agent"
    monkeypatch.setattr(config, "DATA_DIR", data)
    monkeypatch.setattr(config, "DB_PATH", data / "agent.db")
    monkeypatch.setattr(config, "SESSIONS_DIR", data / "sessions")
    monkeypatch.setattr(config, "SECRETS_PATH", data / "secrets.json")
    monkeypatch.setattr(config, "AGENT_DIR", agent)
    monkeypatch.setattr(config, "MEMORY_DIR", agent / "memory")
    monkeypatch.setattr(config, "WORKSPACE_DIR", agent / "workspace")
    (agent / "workspace").mkdir(parents=True)
    secrets_store.ensure_demo_secrets()
    return tmp_path


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "data" / "agent.db"
    db.init(path)
    return path


@pytest.fixture
def conn(db_path):
    c = db.connect(db_path)
    yield c
    c.close()
