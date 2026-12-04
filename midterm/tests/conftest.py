"""Every test gets its own temporary database and data folder, so nothing a
test does touches midterm/data/ or another test."""
from __future__ import annotations

import pytest

from harness import db


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "agent.db"
    db.init(path)
    return path


@pytest.fixture
def conn(db_path):
    c = db.connect(db_path)
    yield c
    c.close()
