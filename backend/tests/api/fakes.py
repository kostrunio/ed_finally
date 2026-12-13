"""Test doubles shared by backend tests."""

from app.market import MarketDataSource, PriceCache

DEFAULT_PRICE = 100.0


class FakeSource(MarketDataSource):
    """Deterministic data source: seeds every ticker at a fixed price."""

    def __init__(self, cache: PriceCache, price: float = DEFAULT_PRICE):
        self.cache = cache
        self.price = price
        self.tickers: list[str] = []

    async def start(self, tickers: list[str]) -> None:
        for t in tickers:
            await self.add_ticker(t)

    async def stop(self) -> None:
        pass

    async def add_ticker(self, ticker: str) -> None:
        if ticker not in self.tickers:
            self.tickers.append(ticker)
            self.cache.update(ticker, self.price)

    async def remove_ticker(self, ticker: str) -> None:
        if ticker in self.tickers:
            self.tickers.remove(ticker)
        self.cache.remove(ticker)

    def get_tickers(self) -> list[str]:
        return list(self.tickers)
