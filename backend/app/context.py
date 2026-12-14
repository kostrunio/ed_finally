"""Shared application context passed to services and routers."""

from dataclasses import dataclass

from app.market import MarketDataSource, PriceCache


@dataclass
class AppContext:
    """Holds the database path, price cache and market data source."""

    db_path: str
    cache: PriceCache
    source: MarketDataSource
