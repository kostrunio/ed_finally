"""Portfolio valuation and trade execution."""

import asyncio

from app import db
from app.context import AppContext

QTY_EPSILON = 1e-6
_background_tasks: set[asyncio.Task] = set()


class TradeError(Exception):
    """A trade failed validation; the message is user-facing."""


def execute_trade(ctx: AppContext, ticker: str, side: str, quantity: float) -> dict:
    """Execute a market order at the cached price and record a snapshot."""
    ticker = ticker.strip().upper()
    quantity = round(float(quantity), 4)
    if side not in ("buy", "sell"):
        raise TradeError("Side must be 'buy' or 'sell'")
    if quantity <= 0:
        raise TradeError("Quantity must be greater than 0")
    price = ctx.cache.get_price(ticker)
    if price is None:
        raise TradeError(f"No price for {ticker} - add it to the watchlist first")

    conn = db.connect(ctx.db_path)
    try:
        if side == "buy":
            _buy(conn, ticker, quantity, price)
        else:
            _sell(ctx, conn, ticker, quantity, price)
        db.insert_trade(conn, ticker, side, quantity, price)
        db.insert_snapshot(conn, total_value(ctx, conn))
    finally:
        conn.close()
    return {"ticker": ticker, "side": side, "quantity": quantity, "price": price}


def _buy(conn, ticker: str, quantity: float, price: float) -> None:
    """Debit cash and update the weighted average cost."""
    cash = db.get_cash(conn)
    cost = quantity * price
    if cost > cash:
        raise TradeError("Insufficient cash")
    position = db.get_position(conn, ticker)
    old_qty = position["quantity"] if position else 0.0
    old_avg = position["avg_cost"] if position else 0.0
    new_qty = old_qty + quantity
    new_avg = (old_qty * old_avg + quantity * price) / new_qty
    db.set_cash(conn, cash - cost)
    db.upsert_position(conn, ticker, new_qty, new_avg)


def _sell(ctx: AppContext, conn, ticker: str, quantity: float, price: float) -> None:
    """Credit cash and reduce the position, deleting it when fully sold."""
    position = db.get_position(conn, ticker)
    held = position["quantity"] if position else 0.0
    if quantity > held + QTY_EPSILON:
        raise TradeError("Insufficient shares")
    db.set_cash(conn, db.get_cash(conn) + quantity * price)
    remaining = held - quantity
    if remaining < QTY_EPSILON:
        db.delete_position(conn, ticker)
        if ticker not in db.get_watchlist(conn):
            _untrack(ctx, ticker)
    else:
        db.upsert_position(conn, ticker, remaining, position["avg_cost"])


def _untrack(ctx: AppContext, ticker: str) -> None:
    """Schedule removal of a ticker from the market data source."""
    task = asyncio.get_running_loop().create_task(ctx.source.remove_ticker(ticker))
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


def total_value(ctx: AppContext, conn) -> float:
    """Cash plus market value of all positions (avg cost if no price)."""
    value = db.get_cash(conn)
    for p in db.get_positions(conn):
        price = ctx.cache.get_price(p["ticker"])
        value += p["quantity"] * (price if price is not None else p["avg_cost"])
    return round(value, 2)


def get_portfolio(ctx: AppContext) -> dict:
    """Return cash, total value and positions with unrealized P&L."""
    conn = db.connect(ctx.db_path)
    try:
        cash = db.get_cash(conn)
        positions = [_position_view(ctx, p) for p in db.get_positions(conn)]
    finally:
        conn.close()
    total = cash + sum(p["market_value"] for p in positions)
    return {"cash_balance": round(cash, 2), "total_value": round(total, 2), "positions": positions}


def _position_view(ctx: AppContext, p: dict) -> dict:
    """Value one position at the latest cached price."""
    price = ctx.cache.get_price(p["ticker"])
    current = price if price is not None else p["avg_cost"]
    market_value = p["quantity"] * current
    pnl = (current - p["avg_cost"]) * p["quantity"]
    pnl_pct = (current / p["avg_cost"] - 1) * 100 if p["avg_cost"] else 0.0
    return {
        "ticker": p["ticker"],
        "quantity": p["quantity"],
        "avg_cost": round(p["avg_cost"], 4),
        "current_price": current,
        "market_value": round(market_value, 2),
        "unrealized_pnl": round(pnl, 2),
        "pnl_percent": round(pnl_pct, 2),
    }
