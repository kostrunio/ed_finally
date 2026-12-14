"""Tests for the LLM chat flow (no network: the LLM call is mocked)."""

import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import db
from app.context import AppContext
from app.llm import chat, client, create_chat_router, handle_chat
from app.llm.prompt import build_messages
from app.llm.schema import ChatResponse
from app.market import PriceCache


class FakeSource:
    """Market source stand-in that seeds the cache on add_ticker."""

    def __init__(self, cache: PriceCache):
        self.cache = cache

    async def add_ticker(self, ticker: str) -> None:
        self.cache.update(ticker, 100.0)

    async def remove_ticker(self, ticker: str) -> None:
        self.cache.remove(ticker)


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    """App context on a fresh seeded database, with AAPL priced at 190."""
    monkeypatch.delenv("LLM_MOCK", raising=False)
    db_path = str(tmp_path / "test.db")
    db.init_db(db_path)
    cache = PriceCache()
    cache.update("AAPL", 190.0)
    return AppContext(db_path=db_path, cache=cache, source=FakeSource(cache))


def fake_llm(monkeypatch, response):
    """Replace the real LLM call with one returning `response` (or raising it)."""

    async def _call(messages):
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(chat, "call_llm", _call)


def stored_messages(ctx):
    conn = db.connect(ctx.db_path)
    try:
        return db.get_recent_chat_messages(conn)
    finally:
        conn.close()


def test_schema_parses_full_response():
    raw = '{"message": "ok", "trades": [{"ticker": "AAPL", "side": "buy", "quantity": 2.5}], "watchlist_changes": [{"ticker": "PYPL", "action": "add"}]}'
    parsed = ChatResponse.model_validate_json(raw)
    assert parsed.trades[0].quantity == 2.5
    assert parsed.watchlist_changes[0].action == "add"


def test_schema_optional_lists_default_empty():
    parsed = ChatResponse.model_validate_json('{"message": "hi"}')
    assert parsed.trades == [] and parsed.watchlist_changes == []


@pytest.mark.parametrize("raw", ["not json", '{"trades": []}', '{"message": "x", "trades": [{"ticker": "A", "side": "hold", "quantity": 1}]}'])
def test_schema_rejects_malformed(raw):
    with pytest.raises(ValueError):
        ChatResponse.model_validate_json(raw)


async def test_call_llm_parses_litellm_response(monkeypatch):
    content = '{"message": "hello", "trades": [], "watchlist_changes": []}'

    async def _acompletion(**kwargs):
        assert kwargs["response_format"] is ChatResponse
        assert kwargs["extra_body"] == client.EXTRA_BODY
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    monkeypatch.setattr(client, "acompletion", _acompletion)
    result = await client.call_llm([{"role": "user", "content": "hi"}])
    assert result.message == "hello"


def test_build_messages_order():
    history = [{"role": "user", "content": "q", "actions": None}, {"role": "assistant", "content": "a", "actions": {}}]
    messages = build_messages({"cash_balance": 1}, [], history, "new")
    assert [m["role"] for m in messages] == ["system", "system", "user", "assistant", "user"]
    assert "FinAlly" in messages[0]["content"]
    assert messages[-1] == {"role": "user", "content": "new"}


async def test_plain_message_stored(ctx, monkeypatch):
    fake_llm(monkeypatch, ChatResponse(message="Hello there"))
    result = await handle_chat(ctx, "hi")
    assert result == {"message": "Hello there", "trades": [], "watchlist_changes": []}
    stored = stored_messages(ctx)
    assert [(m["role"], m["content"]) for m in stored] == [("user", "hi"), ("assistant", "Hello there")]
    assert stored[0]["actions"] is None
    assert stored[1]["actions"] == {"trades": [], "watchlist_changes": []}


async def test_llm_failure_returns_fallback(ctx, monkeypatch):
    fake_llm(monkeypatch, RuntimeError("boom"))
    result = await handle_chat(ctx, "hi")
    assert result == {"message": chat.FALLBACK_MESSAGE, "trades": [], "watchlist_changes": []}
    assert stored_messages(ctx)[-1]["content"] == chat.FALLBACK_MESSAGE


async def test_malformed_json_returns_fallback(ctx, monkeypatch):
    async def _acompletion(**kwargs):
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="nope"))])

    monkeypatch.setattr(client, "acompletion", _acompletion)
    monkeypatch.setattr(chat, "call_llm", client.call_llm)
    result = await handle_chat(ctx, "hi")
    assert result["message"] == chat.FALLBACK_MESSAGE


async def test_watchlist_add_then_buy(ctx, monkeypatch):
    fake_llm(monkeypatch, ChatResponse.model_validate({
        "message": "Added and bought PYPL.",
        "trades": [{"ticker": "PYPL", "side": "buy", "quantity": 2}],
        "watchlist_changes": [{"ticker": "PYPL", "action": "add"}],
    }))
    result = await handle_chat(ctx, "buy 2 pypl")
    assert result["watchlist_changes"] == [{"ticker": "PYPL", "action": "add", "status": "executed"}]
    assert result["trades"] == [{"ticker": "PYPL", "side": "buy", "quantity": 2.0, "price": 100.0, "status": "executed"}]
    assert result["message"] == "Added and bought PYPL."


async def test_failed_actions_reported(ctx, monkeypatch):
    fake_llm(monkeypatch, ChatResponse.model_validate({
        "message": "Trying.",
        "trades": [
            {"ticker": "AAPL", "side": "buy", "quantity": 500},
            {"ticker": "AAPL", "side": "sell", "quantity": 1},
            {"ticker": "AAPL", "side": "buy", "quantity": 1},
        ],
        "watchlist_changes": [{"ticker": "bad1", "action": "add"}],
    }))
    result = await handle_chat(ctx, "do stuff")
    statuses = [(t["status"], t.get("error")) for t in result["trades"]]
    assert statuses == [("failed", "Insufficient cash"), ("failed", "Insufficient shares"), ("executed", None)]
    assert result["watchlist_changes"][0]["status"] == "failed"
    assert "Could not buy 500 AAPL: Insufficient cash" in result["message"]
    assert "Could not sell 1 AAPL: Insufficient shares" in result["message"]
    assert "Could not add BAD1 on the watchlist" in result["message"]
    assert stored_messages(ctx)[-1]["actions"]["trades"] == result["trades"]


async def test_mock_buy(ctx, monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "true")
    fake_llm(monkeypatch, AssertionError("real LLM must not be called"))
    result = await handle_chat(ctx, "Please BUY something")
    assert result["message"] == "Mock: buying 1 share of AAPL."
    assert result["trades"] == [{"ticker": "AAPL", "side": "buy", "quantity": 1.0, "price": 190.0, "status": "executed"}]
    assert len(stored_messages(ctx)) == 2


async def test_mock_plain(ctx, monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "true")
    result = await handle_chat(ctx, "hello")
    assert result == {"message": "Mock response: hello", "trades": [], "watchlist_changes": []}


def test_history_limited_to_last_10(ctx, monkeypatch):
    seen = {}

    async def _call(messages):
        seen["messages"] = messages
        return ChatResponse(message="ok")

    monkeypatch.setattr(chat, "call_llm", _call)
    conn = db.connect(ctx.db_path)
    for i in range(12):
        db.insert_chat_message(conn, "user", f"m{i}")
    conn.close()
    app = FastAPI()
    app.include_router(create_chat_router(ctx))
    response = TestClient(app).post("/api/chat", json={"message": "latest"})
    assert response.status_code == 200
    assert response.json()["message"] == "ok"
    contents = [m["content"] for m in seen["messages"][2:]]
    assert contents == [f"m{i}" for i in range(2, 12)] + ["latest"]
    context = json.loads(seen["messages"][1]["content"].split("\n", 1)[1])
    assert context["portfolio"]["cash_balance"] == 10000.0
