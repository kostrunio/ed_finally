"""Fixtures for API tests: an app on a temp DB with a deterministic price source."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.api.fakes import FakeSource


@pytest.fixture
def client(tmp_path, monkeypatch):
    """TestClient with lifespan running, fixed $100 prices and mock LLM."""
    monkeypatch.setenv("LLM_MOCK", "true")
    app = create_app(db_path=str(tmp_path / "test.db"), static_dir=str(tmp_path / "none"))
    ctx = app.state.ctx
    ctx.source = FakeSource(ctx.cache)
    with TestClient(app) as c:
        c.ctx = ctx
        yield c
