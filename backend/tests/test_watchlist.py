"""Watchlist service tests, including market data source sync."""

import pytest

from app import db
from app.context import AppContext
from app.market import PriceCache
from app.portfolio import execute_trade
from app.watchlist import add_ticker, list_watchlist, remove_ticker, tracked_tickers
from tests.api.fakes import FakeSource


@pytest.fixture
async def ctx(tmp_path):
    """Context on a fresh seeded DB with the default watchlist tracked."""
    path = str(tmp_path / "test.db")
    db.init_db(path)
    cache = PriceCache()
    source = FakeSource(cache)
    conn = db.connect(path)
    await source.start(tracked_tickers(conn))
    conn.close()
    return AppContext(db_path=path, cache=cache, source=source)


def tickers(entries):
    return [e["ticker"] for e in entries]


def test_list_default(ctx):
    entries = list_watchlist(ctx)
    assert len(entries) == 10
    assert entries[0]["price"] == 100.0


def test_list_null_price_when_uncached(ctx):
    ctx.cache.remove("AAPL")
    assert list_watchlist(ctx)[0] == {
        "ticker": "AAPL", "price": None, "previous_price": None, "direction": None,
    }


async def test_add_normalizes_and_tracks(ctx):
    entries = await add_ticker(ctx, " pypl ")
    assert tickers(entries)[-1] == "PYPL"
    assert "PYPL" in ctx.source.get_tickers()
    assert entries[-1]["price"] == 100.0


async def test_add_is_idempotent(ctx):
    await add_ticker(ctx, "PYPL")
    entries = await add_ticker(ctx, "PYPL")
    assert tickers(entries).count("PYPL") == 1


@pytest.mark.parametrize("bad", ["", "TOOLONG", "AB1", "A-B"])
async def test_add_rejects_invalid(ctx, bad):
    with pytest.raises(ValueError):
        await add_ticker(ctx, bad)


async def test_add_accepts_dot(ctx):
    assert "BRK.B" in tickers(await add_ticker(ctx, "brk.b"))


async def test_remove_untracks(ctx):
    entries = await remove_ticker(ctx, "NFLX")
    assert "NFLX" not in tickers(entries)
    assert "NFLX" not in ctx.source.get_tickers()


async def test_remove_is_idempotent(ctx):
    await remove_ticker(ctx, "NFLX")
    assert len(await remove_ticker(ctx, "NFLX")) == 9


async def test_remove_keeps_tracking_held_ticker(ctx):
    execute_trade(ctx, "AAPL", "buy", 1)
    entries = await remove_ticker(ctx, "AAPL")
    assert "AAPL" not in tickers(entries)
    assert "AAPL" in ctx.source.get_tickers()


async def test_tracked_includes_held_off_watchlist(ctx):
    execute_trade(ctx, "AAPL", "buy", 1)
    await remove_ticker(ctx, "AAPL")
    conn = db.connect(ctx.db_path)
    try:
        assert "AAPL" in tracked_tickers(conn)
    finally:
        conn.close()
