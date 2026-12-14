"""Trade execution and portfolio valuation tests."""

import pytest

from app import db
from app.context import AppContext
from app.market import PriceCache
from app.portfolio import TradeError, execute_trade, get_portfolio
from tests.api.fakes import FakeSource


@pytest.fixture
async def ctx(tmp_path):
    """Context on a fresh seeded DB with the default watchlist priced at $100."""
    path = str(tmp_path / "test.db")
    db.init_db(path)
    cache = PriceCache()
    source = FakeSource(cache)
    await source.start(["AAPL", "MSFT"])
    return AppContext(db_path=path, cache=cache, source=source)


def position(ctx, ticker):
    conn = db.connect(ctx.db_path)
    try:
        return db.get_position(conn, ticker)
    finally:
        conn.close()


def test_buy_debits_cash(ctx):
    result = execute_trade(ctx, "aapl", "buy", 10)
    assert result == {"ticker": "AAPL", "side": "buy", "quantity": 10, "price": 100.0}
    assert get_portfolio(ctx)["cash_balance"] == 9000.0


def test_weighted_avg_cost(ctx):
    execute_trade(ctx, "AAPL", "buy", 10)
    ctx.cache.update("AAPL", 130.0)
    execute_trade(ctx, "AAPL", "buy", 20)
    assert position(ctx, "AAPL")["avg_cost"] == pytest.approx(120.0)


def test_quantity_rounded_to_4_places(ctx):
    assert execute_trade(ctx, "AAPL", "buy", 1.234567)["quantity"] == 1.2346


def test_insufficient_cash(ctx):
    with pytest.raises(TradeError, match="Insufficient cash"):
        execute_trade(ctx, "AAPL", "buy", 101)


def test_oversell(ctx):
    execute_trade(ctx, "AAPL", "buy", 5)
    with pytest.raises(TradeError, match="Insufficient shares"):
        execute_trade(ctx, "AAPL", "sell", 6)


def test_sell_without_position(ctx):
    with pytest.raises(TradeError):
        execute_trade(ctx, "AAPL", "sell", 1)


def test_no_price(ctx):
    with pytest.raises(TradeError, match="No price for XYZ - add it to the watchlist first"):
        execute_trade(ctx, "XYZ", "buy", 1)


def test_invalid_side_and_quantity(ctx):
    with pytest.raises(TradeError):
        execute_trade(ctx, "AAPL", "hold", 1)
    with pytest.raises(TradeError):
        execute_trade(ctx, "AAPL", "buy", -1)


def test_partial_sell_keeps_avg_cost(ctx):
    execute_trade(ctx, "AAPL", "buy", 10)
    ctx.cache.update("AAPL", 150.0)
    execute_trade(ctx, "AAPL", "sell", 4)
    p = position(ctx, "AAPL")
    assert p["quantity"] == pytest.approx(6)
    assert p["avg_cost"] == pytest.approx(100.0)
    assert get_portfolio(ctx)["cash_balance"] == pytest.approx(9000 + 600)


def test_sell_at_loss(ctx):
    execute_trade(ctx, "AAPL", "buy", 10)
    ctx.cache.update("AAPL", 80.0)
    pos = get_portfolio(ctx)["positions"][0]
    assert pos["unrealized_pnl"] == -200.0
    assert pos["pnl_percent"] == -20.0
    execute_trade(ctx, "AAPL", "sell", 10)
    assert get_portfolio(ctx)["cash_balance"] == 9800.0


def test_full_sell_deletes_row(ctx):
    execute_trade(ctx, "AAPL", "buy", 10)
    execute_trade(ctx, "AAPL", "sell", 10)
    assert position(ctx, "AAPL") is None
    assert "AAPL" in ctx.source.get_tickers()  # still on the watchlist


async def test_full_sell_untracks_unwatched_ticker(ctx):
    await ctx.source.add_ticker("PYPL")
    execute_trade(ctx, "PYPL", "buy", 1)
    execute_trade(ctx, "PYPL", "sell", 1)
    await _settle()
    assert "PYPL" not in ctx.source.get_tickers()
    assert ctx.cache.get_price("PYPL") is None


def test_trade_records_snapshot(ctx):
    execute_trade(ctx, "AAPL", "buy", 1)
    conn = db.connect(ctx.db_path)
    try:
        assert db.get_snapshots(conn)[-1]["total_value"] == 10000.0
    finally:
        conn.close()


def test_portfolio_values(ctx):
    execute_trade(ctx, "AAPL", "buy", 10)
    ctx.cache.update("AAPL", 110.0)
    body = get_portfolio(ctx)
    assert body["total_value"] == 10100.0
    assert body["positions"][0] == {
        "ticker": "AAPL", "quantity": 10, "avg_cost": 100.0, "current_price": 110.0,
        "market_value": 1100.0, "unrealized_pnl": 100.0, "pnl_percent": 10.0,
    }


async def _settle():
    """Let scheduled background tasks run."""
    import asyncio

    await asyncio.sleep(0)
    await asyncio.sleep(0)
