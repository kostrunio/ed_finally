"""Tests for the app.db persistence layer."""

import pytest

from app import db


@pytest.fixture
def conn(tmp_path):
    """Initialized connection to a temporary database."""
    path = str(tmp_path / "sub" / "test.db")
    db.init_db(path)
    c = db.connect(path)
    yield c
    c.close()


def test_get_db_path_env(monkeypatch):
    monkeypatch.setenv("DB_PATH", "/x/y.db")
    assert db.get_db_path() == "/x/y.db"


def test_get_db_path_default(monkeypatch):
    monkeypatch.delenv("DB_PATH", raising=False)
    assert db.get_db_path().endswith("db/finally.db")


def test_seed_defaults(conn):
    assert db.get_cash(conn) == 10000.0
    assert db.get_watchlist(conn) == [
        "AAPL", "GOOGL", "MSFT", "AMZN", "TSLA", "NVDA", "META", "JPM", "V", "NFLX"
    ]


def test_init_db_idempotent_does_not_reseed(tmp_path):
    path = str(tmp_path / "t.db")
    db.init_db(path)
    c = db.connect(path)
    db.set_cash(c, 5.0)
    db.remove_watchlist_ticker(c, "AAPL")
    db.init_db(path)
    assert db.get_cash(c) == 5.0
    assert "AAPL" not in db.get_watchlist(c)
    c.close()


def test_watchlist_add_remove_idempotent(conn):
    db.add_watchlist_ticker(conn, "PYPL")
    db.add_watchlist_ticker(conn, "PYPL")
    assert db.get_watchlist(conn)[-1] == "PYPL"
    assert db.get_watchlist(conn).count("PYPL") == 1
    db.remove_watchlist_ticker(conn, "PYPL")
    db.remove_watchlist_ticker(conn, "PYPL")
    assert "PYPL" not in db.get_watchlist(conn)


def test_positions_crud(conn):
    assert db.get_position(conn, "AAPL") is None
    db.upsert_position(conn, "AAPL", 10, 190.0)
    db.upsert_position(conn, "AAPL", 15, 192.0)
    pos = db.get_position(conn, "AAPL")
    assert (pos["quantity"], pos["avg_cost"]) == (15, 192.0)
    assert pos["updated_at"].endswith("Z")
    assert [p["ticker"] for p in db.get_positions(conn)] == ["AAPL"]
    db.delete_position(conn, "AAPL")
    assert db.get_positions(conn) == []


def test_insert_trade(conn):
    trade = db.insert_trade(conn, "AAPL", "buy", 2.5, 190.0)
    assert trade["ticker"] == "AAPL" and trade["side"] == "buy"
    assert trade["executed_at"].endswith("Z")
    row = conn.execute("SELECT * FROM trades WHERE id = ?", (trade["id"],)).fetchone()
    assert row["user_id"] == "default" and row["quantity"] == 2.5


def test_snapshots_oldest_first(conn):
    db.insert_snapshot(conn, 10000.0)
    db.insert_snapshot(conn, 10050.0)
    snaps = db.get_snapshots(conn)
    assert [s["total_value"] for s in snaps] == [10000.0, 10050.0]
    assert set(snaps[0]) == {"total_value", "recorded_at"}


def test_chat_messages_recent_oldest_first(conn):
    for i in range(12):
        db.insert_chat_message(conn, "user", f"m{i}")
    db.insert_chat_message(conn, "assistant", "done", {"trades": [], "watchlist_changes": []})
    msgs = db.get_recent_chat_messages(conn)
    assert len(msgs) == 10
    assert msgs[0]["content"] == "m3"
    assert msgs[-1] == {
        "role": "assistant",
        "content": "done",
        "actions": {"trades": [], "watchlist_changes": []},
    }
    assert msgs[0]["actions"] is None
