"""SQLite persistence layer for FinAlly (stdlib sqlite3)."""

from .connection import connect, get_db_path, init_db
from .repository import (
    add_watchlist_ticker,
    delete_position,
    get_cash,
    get_position,
    get_positions,
    get_recent_chat_messages,
    get_snapshots,
    get_watchlist,
    insert_chat_message,
    insert_snapshot,
    insert_trade,
    remove_watchlist_ticker,
    set_cash,
    upsert_position,
)

__all__ = [
    "get_db_path",
    "connect",
    "init_db",
    "get_cash",
    "set_cash",
    "get_watchlist",
    "add_watchlist_ticker",
    "remove_watchlist_ticker",
    "get_positions",
    "get_position",
    "upsert_position",
    "delete_position",
    "insert_trade",
    "insert_snapshot",
    "get_snapshots",
    "insert_chat_message",
    "get_recent_chat_messages",
]
