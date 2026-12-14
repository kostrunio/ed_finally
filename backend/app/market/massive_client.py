"""Massive (Polygon.io) API client for real market data."""

from __future__ import annotations

import asyncio
import logging
import time

from massive import RESTClient
from massive.rest.models import SnapshotMarketType

from .cache import PriceCache
from .interface import MarketDataSource

logger = logging.getLogger(__name__)


class MassiveDataSource(MarketDataSource):
    """MarketDataSource backed by the Massive (Polygon.io) REST API.

    Polls GET /v2/snapshot/locale/us/markets/stocks/tickers for all watched
    tickers in a single API call, then writes results to the PriceCache.

    Rate limits:
      - Free tier: 5 req/min → poll every 15s (default)
      - Paid tiers: higher limits → poll every 2-5s
    """

    def __init__(
        self,
        api_key: str,
        price_cache: PriceCache,
        poll_interval: float = 15.0,
    ) -> None:
        self._api_key = api_key
        self._cache = price_cache
        self._interval = poll_interval
        self._tickers: list[str] = []
        self._task: asyncio.Task | None = None
        self._client: RESTClient | None = None

    async def start(self, tickers: list[str]) -> None:
        if self._task and not self._task.done():
            await self.stop()
        self._client = RESTClient(api_key=self._api_key)
        self._tickers = [_normalise(t) for t in tickers]

        # Do an immediate first poll so the cache has data right away
        await self._poll_once()

        self._task = asyncio.create_task(self._poll_loop(), name="massive-poller")
        logger.info(
            "Massive poller started: %d tickers, %.1fs interval",
            len(tickers),
            self._interval,
        )

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        self._client = None
        logger.info("Massive poller stopped")

    async def add_ticker(self, ticker: str) -> None:
        ticker = _normalise(ticker)
        if ticker in self._tickers:
            return
        self._tickers.append(ticker)
        # Poll just this ticker so it has a price right away
        await self._poll_once([ticker])
        logger.info("Massive: added ticker %s", ticker)

    async def remove_ticker(self, ticker: str) -> None:
        ticker = _normalise(ticker)
        self._tickers = [t for t in self._tickers if t != ticker]
        self._cache.remove(ticker)
        logger.info("Massive: removed ticker %s", ticker)

    def get_tickers(self) -> list[str]:
        return list(self._tickers)

    # --- Internal ---

    async def _poll_loop(self) -> None:
        """Poll on interval. First poll already happened in start()."""
        while True:
            await asyncio.sleep(self._interval)
            await self._poll_once()

    async def _poll_once(self, tickers: list[str] | None = None) -> None:
        """Execute one poll cycle: fetch snapshots, update cache.

        Polls all tracked tickers unless a subset is given.
        """
        if tickers is None:
            tickers = self._tickers
        if not tickers or not self._client:
            return

        try:
            # The Massive RESTClient is synchronous — run in a thread to
            # avoid blocking the event loop.
            snapshots = await asyncio.to_thread(self._fetch_snapshots, tickers)
            processed = 0
            tracked = set(self._tickers)
            for snap in snapshots:
                if snap.ticker not in tracked:
                    # Removed (or never added) while the fetch was in flight
                    continue
                priced = _price_of(snap)
                if priced is None:
                    logger.warning("Skipping snapshot for %s: no price data", snap.ticker)
                    continue
                price, timestamp = priced
                self._cache.update(ticker=snap.ticker, price=price, timestamp=timestamp)
                processed += 1
            logger.debug("Massive poll: updated %d/%d tickers", processed, len(tickers))

        except Exception as e:
            logger.exception("Massive poll failed: %s", e)
            # Don't re-raise — the loop will retry on the next interval.
            # Common failures: 401 (bad key), 429 (rate limit), network errors.

    def _fetch_snapshots(self, tickers: list[str]) -> list:
        """Synchronous call to the Massive REST API. Runs in a thread."""
        return self._client.get_snapshot_all(
            market_type=SnapshotMarketType.STOCKS,
            tickers=tickers,
        )


def _normalise(ticker: str) -> str:
    return ticker.upper().strip()


def _price_of(snap) -> tuple[float, float] | None:
    """Return (price, unix_seconds) from a TickerSnapshot, or None if unpriced.

    Prefers the last trade (sip_timestamp is in nanoseconds). Plans without
    last-trade access fall back to the latest minute bar, then the day bar
    (bar timestamps are in milliseconds).
    """
    trade = snap.last_trade
    if trade and trade.price:
        return trade.price, trade.sip_timestamp / 1e9
    for bar in (snap.min, snap.day):
        if bar and bar.close:
            ts_ms = bar.timestamp or time.time() * 1000
            return bar.close, ts_ms / 1000
    return None
