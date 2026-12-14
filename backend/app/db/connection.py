"""Database location, connection and initialization (schema + seed)."""

import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_USER = "default"
DEFAULT_CASH = 10000.0
DEFAULT_WATCHLIST = ["AAPL", "GOOGL", "MSFT", "AMZN", "TSLA", "NVDA", "META", "JPM", "V", "NFLX"]


def now_iso() -> str:
    """Return the current UTC time as an ISO-8601 string ending in 'Z'."""
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def get_db_path() -> str:
    """Return env DB_PATH, else <project-root>/db/finally.db."""
    return os.environ.get("DB_PATH") or str(PROJECT_ROOT / "db" / "finally.db")


def connect(db_path: str) -> sqlite3.Connection:
    """Open a connection with Row factory, creating the parent directory if needed."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str) -> None:
    """Create tables if missing and seed the default user and watchlist (idempotent)."""
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA_PATH.read_text())
        _seed(conn)
    finally:
        conn.close()


def _seed(conn: sqlite3.Connection) -> None:
    """Seed the default user and watchlist only when the user does not exist yet."""
    exists = conn.execute("SELECT 1 FROM users_profile WHERE id = ?", (DEFAULT_USER,)).fetchone()
    if exists:
        return
    ts = now_iso()
    conn.execute(
        "INSERT INTO users_profile (id, cash_balance, created_at) VALUES (?, ?, ?)",
        (DEFAULT_USER, DEFAULT_CASH, ts),
    )
    conn.executemany(
        "INSERT OR IGNORE INTO watchlist (user_id, ticker, added_at) VALUES (?, ?, ?)",
        [(DEFAULT_USER, t, ts) for t in DEFAULT_WATCHLIST],
    )
    conn.commit()
