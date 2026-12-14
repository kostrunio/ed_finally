"""Repository functions. Each takes an open connection and commits its own writes."""

import json
import sqlite3
import uuid

from .connection import now_iso


def get_cash(conn: sqlite3.Connection, user_id: str = "default") -> float:
    """Return the user's cash balance."""
    row = conn.execute("SELECT cash_balance FROM users_profile WHERE id = ?", (user_id,)).fetchone()
    return row["cash_balance"]


def set_cash(conn: sqlite3.Connection, cash: float, user_id: str = "default") -> None:
    """Set the user's cash balance."""
    conn.execute("UPDATE users_profile SET cash_balance = ? WHERE id = ?", (cash, user_id))
    conn.commit()


def get_watchlist(conn: sqlite3.Connection, user_id: str = "default") -> list[str]:
    """Return watched tickers in the order they were added."""
    rows = conn.execute(
        "SELECT ticker FROM watchlist WHERE user_id = ? ORDER BY added_at, rowid", (user_id,)
    ).fetchall()
    return [r["ticker"] for r in rows]


def add_watchlist_ticker(conn: sqlite3.Connection, ticker: str, user_id: str = "default") -> None:
    """Add a ticker to the watchlist; no-op if already present."""
    conn.execute(
        "INSERT OR IGNORE INTO watchlist (user_id, ticker, added_at) VALUES (?, ?, ?)",
        (user_id, ticker, now_iso()),
    )
    conn.commit()


def remove_watchlist_ticker(conn: sqlite3.Connection, ticker: str, user_id: str = "default") -> None:
    """Remove a ticker from the watchlist; no-op if absent."""
    conn.execute("DELETE FROM watchlist WHERE user_id = ? AND ticker = ?", (user_id, ticker))
    conn.commit()


def get_positions(conn: sqlite3.Connection, user_id: str = "default") -> list[dict]:
    """Return all positions as dicts: ticker, quantity, avg_cost, updated_at."""
    rows = conn.execute(
        "SELECT ticker, quantity, avg_cost, updated_at FROM positions WHERE user_id = ? ORDER BY ticker",
        (user_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_position(conn: sqlite3.Connection, ticker: str, user_id: str = "default") -> dict | None:
    """Return one position as a dict, or None if not held."""
    row = conn.execute(
        "SELECT ticker, quantity, avg_cost, updated_at FROM positions WHERE user_id = ? AND ticker = ?",
        (user_id, ticker),
    ).fetchone()
    return dict(row) if row else None


def upsert_position(
    conn: sqlite3.Connection, ticker: str, quantity: float, avg_cost: float, user_id: str = "default"
) -> None:
    """Insert or replace a position's quantity and average cost."""
    conn.execute(
        "INSERT INTO positions (user_id, ticker, quantity, avg_cost, updated_at) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT (user_id, ticker) DO UPDATE SET "
        "quantity = excluded.quantity, avg_cost = excluded.avg_cost, updated_at = excluded.updated_at",
        (user_id, ticker, quantity, avg_cost, now_iso()),
    )
    conn.commit()


def delete_position(conn: sqlite3.Connection, ticker: str, user_id: str = "default") -> None:
    """Delete a position row."""
    conn.execute("DELETE FROM positions WHERE user_id = ? AND ticker = ?", (user_id, ticker))
    conn.commit()


def insert_trade(
    conn: sqlite3.Connection,
    ticker: str,
    side: str,
    quantity: float,
    price: float,
    user_id: str = "default",
) -> dict:
    """Append a trade to the log and return it as a dict."""
    trade = {
        "id": str(uuid.uuid4()),
        "ticker": ticker,
        "side": side,
        "quantity": quantity,
        "price": price,
        "executed_at": now_iso(),
    }
    conn.execute(
        "INSERT INTO trades (id, user_id, ticker, side, quantity, price, executed_at) "
        "VALUES (:id, :user_id, :ticker, :side, :quantity, :price, :executed_at)",
        {**trade, "user_id": user_id},
    )
    conn.commit()
    return trade


def insert_snapshot(conn: sqlite3.Connection, total_value: float, user_id: str = "default") -> None:
    """Record a portfolio value snapshot."""
    conn.execute(
        "INSERT INTO portfolio_snapshots (id, user_id, total_value, recorded_at) VALUES (?, ?, ?, ?)",
        (str(uuid.uuid4()), user_id, total_value, now_iso()),
    )
    conn.commit()


def get_snapshots(conn: sqlite3.Connection, user_id: str = "default") -> list[dict]:
    """Return snapshots (total_value, recorded_at), oldest first."""
    rows = conn.execute(
        "SELECT total_value, recorded_at FROM portfolio_snapshots WHERE user_id = ? "
        "ORDER BY recorded_at, rowid",
        (user_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def insert_chat_message(
    conn: sqlite3.Connection,
    role: str,
    content: str,
    actions: dict | None = None,
    user_id: str = "default",
) -> None:
    """Store a chat message; actions is serialized to JSON."""
    conn.execute(
        "INSERT INTO chat_messages (id, user_id, role, content, actions, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            str(uuid.uuid4()),
            user_id,
            role,
            content,
            json.dumps(actions) if actions is not None else None,
            now_iso(),
        ),
    )
    conn.commit()


def get_recent_chat_messages(
    conn: sqlite3.Connection, limit: int = 10, user_id: str = "default"
) -> list[dict]:
    """Return the last `limit` messages (role, content, actions), oldest first."""
    rows = conn.execute(
        "SELECT role, content, actions FROM chat_messages WHERE user_id = ? "
        "ORDER BY created_at DESC, rowid DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()
    return [
        {"role": r["role"], "content": r["content"], "actions": json.loads(r["actions"]) if r["actions"] else None}
        for r in reversed(rows)
    ]
