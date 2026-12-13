"""Watchlist management, kept in sync with the market data source."""

import re

from app import db
from app.context import AppContext

TICKER_RE = re.compile(r"^[A-Z.]{1,6}$")


def normalize_ticker(ticker: str) -> str:
    """Uppercase and validate a ticker symbol; raises ValueError if invalid."""
    ticker = ticker.strip().upper()
    if not TICKER_RE.match(ticker):
        raise ValueError(f"Invalid ticker: {ticker}")
    return ticker


async def add_ticker(ctx: AppContext, ticker: str) -> list[dict]:
    """Add a ticker to the watchlist and start tracking its price."""
    ticker = normalize_ticker(ticker)
    conn = db.connect(ctx.db_path)
    try:
        db.add_watchlist_ticker(conn, ticker)
    finally:
        conn.close()
    await ctx.source.add_ticker(ticker)
    return list_watchlist(ctx)


async def remove_ticker(ctx: AppContext, ticker: str) -> list[dict]:
    """Remove a ticker from the watchlist; stop tracking it unless held."""
    ticker = ticker.strip().upper()
    conn = db.connect(ctx.db_path)
    try:
        db.remove_watchlist_ticker(conn, ticker)
        held = db.get_position(conn, ticker) is not None
    finally:
        conn.close()
    if not held:
        await ctx.source.remove_ticker(ticker)
    return list_watchlist(ctx)


def list_watchlist(ctx: AppContext) -> list[dict]:
    """Return watchlist tickers with their latest cached prices."""
    conn = db.connect(ctx.db_path)
    try:
        tickers = db.get_watchlist(conn)
    finally:
        conn.close()
    return [_entry(ctx, t) for t in tickers]


def _entry(ctx: AppContext, ticker: str) -> dict:
    """Build one watchlist entry; price fields are None without a cached price."""
    update = ctx.cache.get(ticker)
    if update is None:
        return {"ticker": ticker, "price": None, "previous_price": None, "direction": None}
    return {
        "ticker": ticker,
        "price": update.price,
        "previous_price": update.previous_price,
        "direction": update.direction,
    }


def tracked_tickers(conn) -> list[str]:
    """Watchlist tickers plus tickers with open positions."""
    tickers = db.get_watchlist(conn)
    held = [p["ticker"] for p in db.get_positions(conn) if p["ticker"] not in tickers]
    return tickers + held
