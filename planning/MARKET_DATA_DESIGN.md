# Market Data Backend — Detailed Design

**Date:** 2026-12-13
**Scope:** everything FinAlly needs for prices: the unified Python API, the GBM simulator, the Massive (Polygon.io) REST client, the shared price cache, SSE streaming and the integration points used by the rest of the backend.
**Code:** `backend/app/market/` (Python 3.12, FastAPI, `numpy`, `massive`).

This document is the single implementation reference for market data. It replaces `archive/MARKET_DATA_DESIGN.md`. It is consistent with `PLAN.md` sections 6 to 8 and with the reference docs `MARKET_INTERFACE.md`, `MARKET_SIMULATOR.md` and `MASSIVE_API.md`.

Every module below is given in full. Most of it matches the code in `backend/app/market/` today. Changes to that code are marked **[CHANGE]** in the text and summarised in section 14, so an agent can bring the code in line with this design in one pass.

---

## Contents

1. Requirements
2. Architecture
3. Data model: `models.py`
4. Price cache: `cache.py`
5. Unified interface: `interface.py`
6. Simulator seed data: `seed_prices.py`
7. GBM simulator: `simulator.py`
8. Massive client: `massive_client.py`
9. Factory: `factory.py`
10. SSE streaming: `stream.py`
11. Package API: `__init__.py`
12. Application integration (lifespan, watchlist, trades, frontend)
13. Errors and edge cases
14. Changes from the current code
15. Testing
16. Configuration and tuning

---

## 1. Requirements

From `PLAN.md`:

| # | Requirement | Where |
|---|---|---|
| R1 | One abstract interface, two implementations; downstream code doesn't depend on the source | §5, §7, §8 |
| R2 | A non-empty `MASSIVE_API_KEY` selects Massive; otherwise the simulator runs | §9 |
| R3 | Simulator: GBM, ~500 ms ticks, correlated sectors, random 2-5% events, realistic seeds | §6, §7 |
| R4 | Massive: REST polling of all tracked tickers in one call; 15 s default interval; 2-15 s on paid tiers | §8 |
| R5 | A single in-memory cache holds the latest price, the previous price and a timestamp for each ticker | §4 |
| R6 | Tracked set = watchlist ∪ open positions; `add_ticker()` gives a price right away | §12.3 |
| R7 | `GET /api/stream/prices`: `retry: 1000` first, then one event with **all** tickers whenever anything changed | §10 |
| R8 | `change`, `change_percent` and `direction` are relative to the previous tick | §3 |
| R9 | Ticker validation `^[A-Z.]{1,6}$`; unknown tickers get a random $50-$300 seed in the simulator | §6, §12.3 |
| R10 | Trades fail with `"No price for XYZ - add it to the watchlist first"` when the cache has no price | §12.4 |

---

## 2. Architecture

```
                    create_market_data_source(cache)          (factory.py)
                     │ MASSIVE_API_KEY set?
           ┌─────yes─┴──no──────────┐
           ▼                        ▼
   MassiveDataSource          SimulatorDataSource
   (REST poll, 15 s,          (GBMSimulator.step(), 500 ms,
    asyncio.to_thread)         on the event loop)
           │ cache.update(ticker, price, ts)
           └───────────┬────────────┘
                       ▼
                  PriceCache  ── latest PriceUpdate per ticker + version counter
                       │ reads only
     ┌─────────────────┼──────────────────────┬───────────────────────┐
     ▼                 ▼                      ▼                       ▼
SSE /api/stream/   GET /api/watchlist   portfolio valuation      trade execution
prices             (price fields)       (GET /api/portfolio,     (fill price)
                                         30 s snapshots, LLM)
```

Principles:

- **Push, don't pull.** A source writes to the cache on its own schedule. Consumers read the cache and never ask the source for a price.
- **The cache is the only shared state.** Sources don't know about SSE, routes or the database. Routes don't know which source is running.
- **Identical output.** Both sources produce `PriceUpdate` objects through `PriceCache.update()`, so the SSE payload is the same in both modes.
- **Never die.** A failed simulator step or API poll is logged and the loop carries on. The stream must outlive any single error.
- **The API layer owns the tracked-ticker policy.** The source tracks whatever it is told. The rule "watchlist ∪ positions" lives in the route and service code (§12.3), where the database is.

### File layout

```
backend/app/market/
├── __init__.py        # public API re-exports
├── models.py          # PriceUpdate (frozen dataclass)
├── cache.py           # PriceCache (thread-safe, versioned)
├── interface.py       # MarketDataSource (ABC)
├── seed_prices.py     # seed prices, GBM params, correlation constants
├── simulator.py       # GBMSimulator (math) + SimulatorDataSource (async adapter)
├── massive_client.py  # MassiveDataSource (REST poller) + _price_of()
├── factory.py         # create_market_data_source()
└── stream.py          # create_stream_router() → GET /api/stream/prices
```

Dependencies (in `backend/pyproject.toml`): `fastapi`, `uvicorn[standard]`, `numpy>=2`, `massive>=1.0.0` (2.2.0 locked). Tests: `pytest`, `pytest-asyncio` (`asyncio_mode = "auto"`), `pytest-cov`. Add `httpx` to the `dev` extra for the SSE test in §15.6.

---

## 3. Data model: `models.py`

`PriceUpdate` is the one value type that flows from sources to consumers. It is immutable, so it can be shared across threads and SSE clients without copying.

```python
# file: backend/app/market/models.py
"""Data models for market data."""

from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class PriceUpdate:
    """Immutable snapshot of a single ticker's price at a point in time."""

    ticker: str
    price: float
    previous_price: float
    timestamp: float = field(default_factory=time.time)  # Unix seconds

    @property
    def change(self) -> float:
        """Absolute price change from previous update."""
        return round(self.price - self.previous_price, 4)

    @property
    def change_percent(self) -> float:
        """Percentage change from previous update."""
        if self.previous_price == 0:
            return 0.0
        return round((self.price - self.previous_price) / self.previous_price * 100, 4)

    @property
    def direction(self) -> str:
        """'up', 'down', or 'flat'."""
        if self.price > self.previous_price:
            return "up"
        elif self.price < self.previous_price:
            return "down"
        return "flat"

    def to_dict(self) -> dict:
        """Serialize for JSON / SSE transmission."""
        return {
            "ticker": self.ticker,
            "price": self.price,
            "previous_price": self.previous_price,
            "timestamp": self.timestamp,
            "change": self.change,
            "change_percent": self.change_percent,
            "direction": self.direction,
        }
```

Example:

```python
>>> u = PriceUpdate("AAPL", price=190.12, previous_price=190.05, timestamp=1765550000.5)
>>> u.to_dict()
{'ticker': 'AAPL', 'price': 190.12, 'previous_price': 190.05, 'timestamp': 1765550000.5,
 'change': 0.07, 'change_percent': 0.0368, 'direction': 'up'}
```

Design notes:

- `change`, `change_percent` and `direction` are derived properties, so they can't disagree with `price` and `previous_price`.
- `change_percent` is in percent (0.0368 means 0.0368%), rounded to 4 dp. Tick-to-tick moves are tiny, so 2 dp would round most of them to zero.
- The "change since page load" shown in the watchlist is computed by the frontend (PLAN §10), not here.

---

## 4. Price cache: `cache.py`

```python
# file: backend/app/market/cache.py
"""Thread-safe in-memory price cache."""

from __future__ import annotations

import time
from threading import Lock

from .models import PriceUpdate


class PriceCache:
    """Thread-safe in-memory cache of the latest price for each ticker.

    Writers: SimulatorDataSource or MassiveDataSource (one at a time).
    Readers: SSE streaming endpoint, portfolio valuation, trade execution.
    """

    def __init__(self) -> None:
        self._prices: dict[str, PriceUpdate] = {}
        self._lock = Lock()
        self._version: int = 0  # Monotonically increasing; bumped on every change

    def update(self, ticker: str, price: float, timestamp: float | None = None) -> PriceUpdate:
        """Record a new price for a ticker. Returns the created PriceUpdate.

        previous_price is taken from the cached entry. On the first update for a
        ticker, previous_price == price (direction 'flat').
        """
        with self._lock:
            ts = time.time() if timestamp is None else timestamp
            prev = self._prices.get(ticker)
            previous_price = prev.price if prev else price

            update = PriceUpdate(
                ticker=ticker,
                price=round(price, 2),
                previous_price=round(previous_price, 2),
                timestamp=ts,
            )
            self._prices[ticker] = update
            self._version += 1
            return update

    def get(self, ticker: str) -> PriceUpdate | None:
        """Get the latest price for a single ticker, or None if unknown."""
        with self._lock:
            return self._prices.get(ticker)

    def get_all(self) -> dict[str, PriceUpdate]:
        """Snapshot of all current prices. Returns a shallow copy."""
        with self._lock:
            return dict(self._prices)

    def get_price(self, ticker: str) -> float | None:
        """Convenience: get just the price float, or None."""
        update = self.get(ticker)
        return update.price if update else None

    def remove(self, ticker: str) -> None:
        """Remove a ticker from the cache (e.g., when it is no longer tracked)."""
        with self._lock:
            if self._prices.pop(ticker, None) is not None:
                self._version += 1  # removal is a change the SSE stream must publish

    @property
    def version(self) -> int:
        """Current version counter. Useful for SSE change detection."""
        with self._lock:
            return self._version

    def __len__(self) -> int:
        with self._lock:
            return len(self._prices)

    def __contains__(self, ticker: str) -> bool:
        with self._lock:
            return ticker in self._prices
```

**Why a version counter.** SSE clients poll the cache every 500 ms. Comparing one integer is O(1) and tells the stream whether to send anything. Comparing timestamps or dicts would mean copying the whole cache on every poll.

**Why a `threading.Lock` and not an `asyncio.Lock`.** The Massive client makes its HTTP calls through `asyncio.to_thread`, and portfolio code may read from worker threads. A plain lock works from both threads and coroutines, and the critical sections are a few dict operations, so it never blocks the event loop noticeably.

**[CHANGE] three small fixes** compared with today's `cache.py`:

1. `remove()` bumps `version`. Without it, removing a ticker (say from a quiet Massive cache between polls) doesn't trigger an SSE event, and the frontend keeps showing the removed ticker until the next price change.
2. `version` is read under the lock. It's atomic on CPython with the GIL, but not guaranteed on free-threaded 3.13t+ builds, and the rest of the class already takes the lock.
3. `timestamp is None` instead of `timestamp or time.time()`, so a timestamp of `0.0` (used in tests) is kept rather than replaced by the current time.

---

## 5. Unified interface: `interface.py`

```python
# file: backend/app/market/interface.py
"""Abstract interface for market data sources."""

from __future__ import annotations

from abc import ABC, abstractmethod


class MarketDataSource(ABC):
    """Contract for market data providers.

    Implementations push price updates into a shared PriceCache on their own
    schedule. Downstream code never calls the data source directly for prices —
    it reads from the cache.

    Lifecycle:
        source = create_market_data_source(cache)
        await source.start(["AAPL", "GOOGL", ...])
        # ... app runs ...
        await source.add_ticker("TSLA")
        await source.remove_ticker("GOOGL")
        # ... app shutting down ...
        await source.stop()

    Tickers are normalised (strip + upper) by every method that accepts them.
    """

    @abstractmethod
    async def start(self, tickers: list[str]) -> None:
        """Begin producing price updates for the given tickers.

        Seeds the cache with a first price for every ticker it can price, then
        starts a background task that periodically writes to the PriceCache.
        Must be called exactly once.
        """

    @abstractmethod
    async def stop(self) -> None:
        """Stop the background task and release resources.

        Safe to call multiple times. After stop(), the source will not write
        to the cache again.
        """

    @abstractmethod
    async def add_ticker(self, ticker: str) -> None:
        """Add a ticker to the active set. No-op if already present.

        Must give the ticker a cached price before returning, if the source can
        price it, so the caller can trade it right away.
        """

    @abstractmethod
    async def remove_ticker(self, ticker: str) -> None:
        """Remove a ticker from the active set. No-op if not present.

        Also removes the ticker from the PriceCache.
        """

    @abstractmethod
    def get_tickers(self) -> list[str]:
        """Return the current list of actively tracked tickers."""


def normalize_ticker(ticker: str) -> str:
    """Canonical form used by every source and the cache: 'aapl ' -> 'AAPL'."""
    return ticker.strip().upper()
```

Contract summary:

| Method | Simulator | Massive |
|---|---|---|
| `start(tickers)` | builds `GBMSimulator`, seeds cache at seed prices, starts 500 ms loop | creates `RESTClient`, polls once right away, starts 15 s loop |
| `add_ticker(t)` | adds to GBM (rebuilds Cholesky), writes the seed price to the cache | one-ticker poll, so the price is cached before returning |
| `remove_ticker(t)` | drops it from GBM, removes it from the cache | drops it from the poll list, removes it from the cache |
| `stop()` | cancels the task (idempotent) | cancels the task, drops the client (idempotent) |
| `get_tickers()` | `GBMSimulator.get_tickers()` | copy of the poll list |

**Why the source writes to the cache instead of returning prices.** The simulator ticks every 500 ms and Massive every 15 s. If consumers pulled from the source, every consumer would need to know its cadence and failure modes. With a cache in the middle, consumers always get the latest known price in O(1). A future multi-user setup can share one cache between many SSE clients.

**[CHANGE]** `normalize_ticker()` is new. Today `MassiveDataSource` uppercases tickers but `SimulatorDataSource` does not, so `add_ticker("tsla")` in simulator mode would track a lowercase ticker. Both sources now call `normalize_ticker()`. *Validation* (`^[A-Z.]{1,6}$`) stays in the API layer (§12.3), which rejects bad input with a 400 before any source sees it.

---

## 6. Simulator seed data: `seed_prices.py`

```python
# file: backend/app/market/seed_prices.py
"""Seed prices and per-ticker parameters for the market simulator."""

# Realistic starting prices for the default watchlist (as of project creation)
SEED_PRICES: dict[str, float] = {
    "AAPL": 190.00,
    "GOOGL": 175.00,
    "MSFT": 420.00,
    "AMZN": 185.00,
    "TSLA": 250.00,
    "NVDA": 800.00,
    "META": 500.00,
    "JPM": 195.00,
    "V": 280.00,
    "NFLX": 600.00,
}

# Per-ticker GBM parameters
# sigma: annualized volatility (higher = more price movement)
# mu: annualized drift / expected return
TICKER_PARAMS: dict[str, dict[str, float]] = {
    "AAPL": {"sigma": 0.22, "mu": 0.05},
    "GOOGL": {"sigma": 0.25, "mu": 0.05},
    "MSFT": {"sigma": 0.20, "mu": 0.05},
    "AMZN": {"sigma": 0.28, "mu": 0.05},
    "TSLA": {"sigma": 0.50, "mu": 0.03},  # High volatility
    "NVDA": {"sigma": 0.40, "mu": 0.08},  # High volatility, strong drift
    "META": {"sigma": 0.30, "mu": 0.05},
    "JPM": {"sigma": 0.18, "mu": 0.04},  # Low volatility (bank)
    "V": {"sigma": 0.17, "mu": 0.04},  # Low volatility (payments)
    "NFLX": {"sigma": 0.35, "mu": 0.05},
}

# Default parameters for tickers not in the list above (dynamically added)
DEFAULT_PARAMS: dict[str, float] = {"sigma": 0.25, "mu": 0.05}

# Random seed range for unknown tickers (PLAN.md section 6)
UNKNOWN_SEED_RANGE: tuple[float, float] = (50.0, 300.0)

# Correlation groups for the simulator's Cholesky decomposition
# Tickers in the same group have higher intra-group correlation
CORRELATION_GROUPS: dict[str, set[str]] = {
    "tech": {"AAPL", "GOOGL", "MSFT", "AMZN", "META", "NVDA", "NFLX"},
    "finance": {"JPM", "V"},
}

# Correlation coefficients
INTRA_TECH_CORR = 0.6  # Tech stocks move together
INTRA_FINANCE_CORR = 0.5  # Finance stocks move together
CROSS_GROUP_CORR = 0.3  # Between sectors / unknown tickers
TSLA_CORR = 0.3  # TSLA does its own thing
```

**[CHANGE]** `UNKNOWN_SEED_RANGE` is new. It replaces the literals `50.0, 300.0` in `simulator.py`, so the PLAN rule lives in one place.

**Positive definiteness.** The correlation matrix can be written as `C = 0.3·J + 0.3·t tᵀ + 0.2·f fᵀ + D`. Here `J` is the all-ones matrix, `t` and `f` are the indicator vectors of the tech group (without TSLA) and the finance group, and `D` is diagonal with entries 0.4 (tech), 0.5 (finance) or 0.7 (others), which fill each diagonal entry to 1. The first three terms are positive semi-definite and `D` is positive definite, so `C` is positive definite and `np.linalg.cholesky` succeeds for any number and mix of tickers. The test in §15.2 checks the full default set plus unknown tickers.

---

## 7. GBM simulator: `simulator.py`

### 7.1 Math

```
S(t+dt) = S(t) · exp( (μ − σ²/2)·dt + σ·√dt·Z )
```

- `dt = 0.5 s / (252 · 6.5 · 3600 s) ≈ 8.48e-8` of a trading year per tick.
- Per-tick standard deviation is `σ·√dt`. For AAPL that is 0.22 · 2.9e-4 ≈ 0.0064%, about 1.2 cents on $190. The move is small but non-zero, so most ticks change the 2-dp price and the UI flashes.
- `Z = L·z` with `z ~ N(0, I)` and `L = cholesky(C)`, which gives draws with correlation matrix `C`.
- Events: with probability `p = 0.001` per ticker per tick, multiply by `1 ± U(0.02, 0.05)`. With 10 tickers at 2 ticks/s, that is one event roughly every 50 s.
- Prices are kept at full precision internally and rounded to 2 dp only on output, so rounding error doesn't build up.

### 7.2 Code

Two classes with separate jobs: `GBMSimulator` holds the pure, synchronous, deterministic-under-seed math, and `SimulatorDataSource` adapts it to the async interface.

```python
# file: backend/app/market/simulator.py
"""GBM-based market simulator."""

from __future__ import annotations

import asyncio
import logging
import math
import random

import numpy as np

from .cache import PriceCache
from .interface import MarketDataSource, normalize_ticker
from .seed_prices import (
    CORRELATION_GROUPS,
    CROSS_GROUP_CORR,
    DEFAULT_PARAMS,
    INTRA_FINANCE_CORR,
    INTRA_TECH_CORR,
    SEED_PRICES,
    TICKER_PARAMS,
    TSLA_CORR,
    UNKNOWN_SEED_RANGE,
)

logger = logging.getLogger(__name__)


class GBMSimulator:
    """Geometric Brownian Motion simulator for correlated stock prices.

    Math:
        S(t+dt) = S(t) * exp((mu - sigma^2/2) * dt + sigma * sqrt(dt) * Z)

    Where:
        S(t)   = current price
        mu     = annualized drift (expected return)
        sigma  = annualized volatility
        dt     = time step as fraction of a trading year
        Z      = correlated standard normal random variable

    The tiny dt (~8.5e-8 for 500ms ticks over 252 trading days * 6.5h/day)
    produces sub-cent moves per tick that accumulate naturally over time.
    """

    # 252 trading days * 6.5 hours/day * 3600 seconds/hour = 5,896,800 seconds
    TRADING_SECONDS_PER_YEAR = 252 * 6.5 * 3600
    DEFAULT_DT = 0.5 / TRADING_SECONDS_PER_YEAR  # ~8.48e-8

    def __init__(
        self,
        tickers: list[str],
        dt: float = DEFAULT_DT,
        event_probability: float = 0.001,
    ) -> None:
        self._dt = dt
        self._event_prob = event_probability

        # Per-ticker state. _tickers order == row order of the Cholesky matrix.
        self._tickers: list[str] = []
        self._prices: dict[str, float] = {}
        self._params: dict[str, dict[str, float]] = {}

        # Cholesky factor of the correlation matrix (None for 0 or 1 tickers)
        self._cholesky: np.ndarray | None = None

        for ticker in tickers:
            self._add_ticker_internal(ticker)
        self._rebuild_cholesky()

    # --- Public API ---

    def step(self) -> dict[str, float]:
        """Advance all tickers by one time step. Returns {ticker: new_price}.

        This is the hot path — called every 500ms. Keep it fast.
        """
        n = len(self._tickers)
        if n == 0:
            return {}

        z_independent = np.random.standard_normal(n)
        if self._cholesky is not None:
            z_correlated = self._cholesky @ z_independent
        else:
            z_correlated = z_independent

        sqrt_dt = math.sqrt(self._dt)
        result: dict[str, float] = {}
        for i, ticker in enumerate(self._tickers):
            params = self._params[ticker]
            mu = params["mu"]
            sigma = params["sigma"]

            drift = (mu - 0.5 * sigma**2) * self._dt
            diffusion = sigma * sqrt_dt * z_correlated[i]
            self._prices[ticker] *= math.exp(drift + diffusion)

            # Random event: ~0.1% chance per tick per ticker
            if random.random() < self._event_prob:
                shock_magnitude = random.uniform(0.02, 0.05)
                shock_sign = random.choice([-1, 1])
                self._prices[ticker] *= 1 + shock_magnitude * shock_sign
                logger.debug(
                    "Random event on %s: %.1f%% %s",
                    ticker,
                    shock_magnitude * 100,
                    "up" if shock_sign > 0 else "down",
                )

            result[ticker] = round(self._prices[ticker], 2)

        return result

    def add_ticker(self, ticker: str) -> None:
        """Add a ticker to the simulation. Rebuilds the correlation matrix."""
        if ticker in self._prices:
            return
        self._add_ticker_internal(ticker)
        self._rebuild_cholesky()

    def remove_ticker(self, ticker: str) -> None:
        """Remove a ticker from the simulation. Rebuilds the correlation matrix."""
        if ticker not in self._prices:
            return
        self._tickers.remove(ticker)
        del self._prices[ticker]
        del self._params[ticker]
        self._rebuild_cholesky()

    def get_price(self, ticker: str) -> float | None:
        """Current (rounded) price for a ticker, or None if not tracked."""
        price = self._prices.get(ticker)
        return round(price, 2) if price is not None else None

    def get_tickers(self) -> list[str]:
        """Return the list of currently tracked tickers."""
        return list(self._tickers)

    # --- Internals ---

    def _add_ticker_internal(self, ticker: str) -> None:
        """Add a ticker without rebuilding Cholesky (for batch initialization)."""
        if ticker in self._prices:
            return
        self._tickers.append(ticker)
        self._prices[ticker] = SEED_PRICES.get(ticker) or random.uniform(*UNKNOWN_SEED_RANGE)
        self._params[ticker] = dict(TICKER_PARAMS.get(ticker, DEFAULT_PARAMS))

    def _rebuild_cholesky(self) -> None:
        """Rebuild the Cholesky factor of the ticker correlation matrix.

        Called only when tickers change, never per tick. O(n^3) but n < 50.
        """
        n = len(self._tickers)
        if n <= 1:
            self._cholesky = None
            return

        corr = np.eye(n)
        for i in range(n):
            for j in range(i + 1, n):
                rho = self._pairwise_correlation(self._tickers[i], self._tickers[j])
                corr[i, j] = rho
                corr[j, i] = rho

        self._cholesky = np.linalg.cholesky(corr)

    @staticmethod
    def _pairwise_correlation(t1: str, t2: str) -> float:
        """Correlation between two tickers, based on sector grouping.

          - TSLA with anything:  0.3 (it does its own thing)
          - Same tech sector:    0.6
          - Same finance sector: 0.5
          - Cross-sector:        0.3
          - Unknown tickers:     0.3
        """
        tech = CORRELATION_GROUPS["tech"]
        finance = CORRELATION_GROUPS["finance"]

        if t1 == "TSLA" or t2 == "TSLA":
            return TSLA_CORR
        if t1 in tech and t2 in tech:
            return INTRA_TECH_CORR
        if t1 in finance and t2 in finance:
            return INTRA_FINANCE_CORR
        return CROSS_GROUP_CORR


class SimulatorDataSource(MarketDataSource):
    """MarketDataSource backed by the GBM simulator.

    Runs a background asyncio task that calls GBMSimulator.step() every
    `update_interval` seconds and writes results to the PriceCache.
    """

    def __init__(
        self,
        price_cache: PriceCache,
        update_interval: float = 0.5,
        event_probability: float = 0.001,
    ) -> None:
        self._cache = price_cache
        self._interval = update_interval
        self._event_prob = event_probability
        self._sim: GBMSimulator | None = None
        self._task: asyncio.Task | None = None

    async def start(self, tickers: list[str]) -> None:
        tickers = list(dict.fromkeys(normalize_ticker(t) for t in tickers))  # dedupe, keep order
        self._sim = GBMSimulator(tickers=tickers, event_probability=self._event_prob)
        # Seed the cache with initial prices so SSE has data immediately
        for ticker in tickers:
            price = self._sim.get_price(ticker)
            if price is not None:
                self._cache.update(ticker=ticker, price=price)
        self._task = asyncio.create_task(self._run_loop(), name="simulator-loop")
        logger.info("Simulator started with %d tickers", len(tickers))

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        logger.info("Simulator stopped")

    async def add_ticker(self, ticker: str) -> None:
        ticker = normalize_ticker(ticker)
        if not self._sim or ticker in self._sim.get_tickers():
            return
        self._sim.add_ticker(ticker)
        # Seed cache immediately so the ticker has a price right away
        price = self._sim.get_price(ticker)
        if price is not None:
            self._cache.update(ticker=ticker, price=price)
        logger.info("Simulator: added ticker %s", ticker)

    async def remove_ticker(self, ticker: str) -> None:
        ticker = normalize_ticker(ticker)
        if self._sim:
            self._sim.remove_ticker(ticker)
        self._cache.remove(ticker)
        logger.info("Simulator: removed ticker %s", ticker)

    def get_tickers(self) -> list[str]:
        return self._sim.get_tickers() if self._sim else []

    async def _run_loop(self) -> None:
        """Core loop: step the simulation, write to cache, sleep."""
        while True:
            try:
                if self._sim:
                    for ticker, price in self._sim.step().items():
                        self._cache.update(ticker=ticker, price=price)
            except Exception:
                logger.exception("Simulator step failed")
            await asyncio.sleep(self._interval)
```

Behaviour notes:

- **No threads.** `step()` is a few microseconds of NumPy work for under 50 tickers, so it runs on the event loop. `add_ticker`, `remove_ticker` and `step` therefore never interleave, and the simulator needs no lock.
- **First cache entry is `flat`.** `start()` writes seed prices, so `previous_price == price`. From the first tick onward, direction is up or down on almost every tick.
- **Restart resets prices.** Simulator state is in memory only. After a restart, prices go back to the seeds, and the portfolio is valued at whatever the current price is. This is acceptable for a demo.
- **[CHANGE]** Compared with today's `simulator.py`: tickers are normalised, `start()` dedupes, `add_ticker` returns early when already tracked (today it rewrites the cache with the unchanged internal price, which publishes a spurious "flat" tick), `get_price` rounds to 2 dp (the cache rounds anyway; this keeps the method's output consistent with `step()`), and `_params` stores a copy of the dict, so tuning one ticker can't mutate the shared `TICKER_PARAMS` entry.

### 7.3 Example run

```python
import numpy as np, random
from app.market.simulator import GBMSimulator

np.random.seed(42); random.seed(42)
sim = GBMSimulator(["AAPL", "MSFT", "TSLA"], event_probability=0.0)
for _ in range(3):
    print(sim.step())
# {'AAPL': 190.01, 'MSFT': 419.98, 'TSLA': 250.01}   (values illustrative)
# ...
```

Interactive check: `cd backend && uv run market_data_demo.py` (Rich dashboard with sparklines and an event log).

---

## 8. Massive client: `massive_client.py`

### 8.1 What we call

| Purpose | Endpoint | SDK call | Plans |
|---|---|---|---|
| Live polling (primary) | `GET /v2/snapshot/locale/us/markets/stocks/tickers?tickers=A,B,C` | `client.get_snapshot_all(SnapshotMarketType.STOCKS, tickers=[...])` | Starter (15-min delayed), Advanced (real-time) |
| EOD fallback (free key) | `GET /v2/aggs/grouped/locale/us/market/stocks/{date}` | `client.get_grouped_daily_aggs(date, adjusted=True)` | all, including Basic |

One snapshot call covers every tracked ticker, so the call rate is independent of watchlist size. The `massive` client is synchronous (urllib3), so it always runs in `asyncio.to_thread`. It already retries 429 and 5xx responses three times with backoff. A final non-200 raises `massive.exceptions.BadResponse(<response body>)`, and an empty key raises `AuthError` in the constructor.

### 8.2 Price extraction

Snapshot fields (see `MASSIVE_API.md` §3): `last_trade.price` with `last_trade.sip_timestamp` in **nanoseconds**; `min`, `day` and `prev_day` are bars with `close` and `timestamp` in **milliseconds**. Starter plans have no `lastTrade`. After 9 PM ET, `day` and `min` are cleared until trading resumes. Fallback order: last trade → minute bar → day bar → previous day bar.

```python
>>> from massive.rest.models import TickerSnapshot
>>> s = TickerSnapshot.from_dict({"ticker": "AAPL",
...     "lastTrade": {"p": 190.1, "t": 1765550000123456789},
...     "min": {"c": 190.05, "t": 1765549980000}})
>>> _price_of(s)
(190.1, 1765550000.1234567)
```

### 8.3 Free-tier (Basic) fallback

A free key gets `NOT_AUTHORIZED` from the snapshot endpoint. Without a fallback, a free-key user sees no prices at all and can't trade, so the app is broken in Massive mode. The design is:

1. On a `BadResponse` whose body contains `NOT_AUTHORIZED` from the snapshot call, switch permanently (for this process) to **EOD mode** and log one warning.
2. In EOD mode, fetch `get_grouped_daily_aggs(date)` for the most recent trading day: walk back from yesterday (UTC) up to 7 days until the result is non-empty, which skips weekends and holidays. One call returns the whole US market (~11k rows), and we keep the full `{ticker: (close, ts)}` dict.
3. Refetch at most once per `eod_refresh` seconds (default 3600). Between refetches, each poll just re-writes the stored prices for the tracked tickers. This takes no API calls, so `add_ticker` in EOD mode is instant and free.
4. Prices are static for the day. That is the honest behaviour of a free key. The SSE stream still sends an event each poll (direction `flat`).

The walk-back costs at most about 3 calls on a Monday (Sun, Sat, Fri), within the 5 calls/min free limit. The client retries a 429 by itself.

### 8.4 Code

```python
# file: backend/app/market/massive_client.py
"""Massive (Polygon.io) API client for real market data."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import time

from massive import RESTClient
from massive.exceptions import BadResponse
from massive.rest.models import SnapshotMarketType

from .cache import PriceCache
from .interface import MarketDataSource, normalize_ticker

logger = logging.getLogger(__name__)

EOD_LOOKBACK_DAYS = 7


class MassiveDataSource(MarketDataSource):
    """MarketDataSource backed by the Massive (Polygon.io) REST API.

    Polls GET /v2/snapshot/locale/us/markets/stocks/tickers for all tracked
    tickers in a single API call, then writes results to the PriceCache.
    Falls back to end-of-day prices (grouped daily aggs) when the key's plan
    has no snapshot access (free Basic tier).

    Rate limits:
      - Free tier: 5 req/min → poll every 15s (default); EOD mode uses ~1 call/hour
      - Paid tiers: effectively unlimited → poll every 2-5s
    """

    def __init__(
        self,
        api_key: str,
        price_cache: PriceCache,
        poll_interval: float = 15.0,
        eod_refresh: float = 3600.0,
    ) -> None:
        self._api_key = api_key
        self._cache = price_cache
        self._interval = poll_interval
        self._eod_refresh = eod_refresh
        self._tickers: list[str] = []
        self._task: asyncio.Task | None = None
        self._client: RESTClient | None = None

        # EOD fallback state
        self._eod_mode = False
        self._eod_prices: dict[str, tuple[float, float]] = {}
        self._eod_fetched_at = 0.0

    async def start(self, tickers: list[str]) -> None:
        self._client = RESTClient(api_key=self._api_key)
        self._tickers = list(dict.fromkeys(normalize_ticker(t) for t in tickers))

        # Immediate first poll so the cache has data right away
        await self._poll_once()

        self._task = asyncio.create_task(self._poll_loop(), name="massive-poller")
        logger.info(
            "Massive poller started: %d tickers, %.1fs interval",
            len(self._tickers),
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
        ticker = normalize_ticker(ticker)
        if ticker in self._tickers:
            return
        self._tickers.append(ticker)
        # Poll just this ticker so it has a price right away
        await self._poll_once([ticker])
        logger.info("Massive: added ticker %s", ticker)

    async def remove_ticker(self, ticker: str) -> None:
        ticker = normalize_ticker(ticker)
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
        """Execute one poll cycle: fetch prices, update cache.

        Polls all tracked tickers unless a subset is given. Never raises.
        """
        tickers = list(tickers or self._tickers)
        if not tickers or not self._client:
            return

        try:
            if self._eod_mode:
                prices = await self._eod_prices_for(tickers)
            else:
                try:
                    prices = await self._snapshot_prices(tickers)
                except BadResponse as e:
                    if "NOT_AUTHORIZED" not in str(e):
                        raise
                    logger.warning(
                        "Massive key has no snapshot access (free plan?); "
                        "falling back to end-of-day prices"
                    )
                    self._eod_mode = True
                    prices = await self._eod_prices_for(tickers)

            processed = 0
            for ticker, (price, timestamp) in prices.items():
                # A remove_ticker() may have run while we awaited the HTTP call:
                # never resurrect a ticker that is no longer tracked.
                if ticker not in self._tickers:
                    continue
                self._cache.update(ticker=ticker, price=price, timestamp=timestamp)
                processed += 1
            logger.debug("Massive poll: updated %d/%d tickers", processed, len(tickers))

        except Exception as e:
            # Don't re-raise — the loop will retry on the next interval.
            # Common failures: 401 (bad key), 429 (rate limit), network errors.
            logger.error("Massive poll failed: %s", e)

    async def _snapshot_prices(self, tickers: list[str]) -> dict[str, tuple[float, float]]:
        snapshots = await asyncio.to_thread(self._fetch_snapshots, tickers)
        prices: dict[str, tuple[float, float]] = {}
        for snap in snapshots:
            priced = _price_of(snap)
            if priced is None:
                logger.warning("Skipping snapshot for %s: no price data", snap.ticker)
                continue
            prices[snap.ticker] = priced
        return prices

    async def _eod_prices_for(self, tickers: list[str]) -> dict[str, tuple[float, float]]:
        if not self._eod_prices or time.time() - self._eod_fetched_at >= self._eod_refresh:
            self._eod_prices = await asyncio.to_thread(self._fetch_grouped_daily)
            self._eod_fetched_at = time.time()
        return {t: self._eod_prices[t] for t in tickers if t in self._eod_prices}

    def _fetch_snapshots(self, tickers: list[str]) -> list:
        """Synchronous call to the Massive REST API. Runs in a thread."""
        return self._client.get_snapshot_all(
            market_type=SnapshotMarketType.STOCKS,
            tickers=tickers,
        )

    def _fetch_grouped_daily(self) -> dict[str, tuple[float, float]]:
        """Whole-market closes for the most recent trading day. Runs in a thread."""
        today = dt.datetime.now(dt.UTC).date()
        for days_back in range(1, EOD_LOOKBACK_DAYS + 1):
            day = today - dt.timedelta(days=days_back)
            bars = self._client.get_grouped_daily_aggs(day.isoformat(), adjusted=True)
            if bars:
                logger.info("Massive EOD prices loaded for %s (%d tickers)", day, len(bars))
                return {
                    b.ticker: (b.close, (b.timestamp or time.time() * 1000) / 1000)
                    for b in bars
                    if b.ticker and b.close
                }
        return {}


def _price_of(snap) -> tuple[float, float] | None:
    """Return (price, unix_seconds) from a TickerSnapshot, or None if unpriced.

    Prefers the last trade (sip_timestamp is in nanoseconds). Plans without
    last-trade access fall back to the latest minute bar, then the day bar,
    then the previous day bar (bar timestamps are in milliseconds).
    """
    trade = snap.last_trade
    if trade and trade.price:
        ts = trade.sip_timestamp / 1e9 if trade.sip_timestamp else time.time()
        return trade.price, ts
    for bar in (snap.min, snap.day, snap.prev_day):
        if bar and bar.close:
            ts_ms = bar.timestamp or time.time() * 1000
            return bar.close, ts_ms / 1000
    return None
```

**[CHANGE]** Compared with today's `massive_client.py`:

1. **Ghost-ticker race fixed.** `_poll_once` awaits the HTTP call in a thread. If `remove_ticker("X")` runs during that await, today's code writes X back into the cache when the response arrives, and X then stays in the SSE stream forever (it's no longer polled, so it is never removed). The `if ticker not in self._tickers: continue` guard prevents this.
2. **Free-tier EOD fallback** (§8.3). This was an open item in `MARKET_INTERFACE.md` §6.
3. **`prev_day` fallback** in `_price_of`, so a Starter key gets a price overnight after the 9 PM ET reset, and a guard for a `last_trade` without `sip_timestamp`.
4. Tickers are normalised and deduped in `start()`.

The private names `_tickers`, `_client`, `_poll_once` and `_fetch_snapshots` are unchanged, so the existing tests in `tests/market/test_massive.py` keep working.

**Known limits (accepted):**

- `start()` awaits the first poll. With the client's 10 s connect and read timeouts and 3 retries, an unreachable API can delay app startup by up to about a minute. It never fails startup, because `_poll_once` swallows the error.
- Non-existent tickers are not validated in Massive mode (PLAN: out of scope). They simply never get a price, so trades on them fail with the standard "No price" error.
- Some error bodies may differ between plans. If a 403 body says something other than `NOT_AUTHORIZED`, the poll just logs an error every cycle. Extend the string check if real-world bodies differ.

---

## 9. Factory: `factory.py`

```python
# file: backend/app/market/factory.py
"""Factory for creating market data sources."""

from __future__ import annotations

import logging
import os

from .cache import PriceCache
from .interface import MarketDataSource
from .massive_client import MassiveDataSource
from .simulator import SimulatorDataSource

logger = logging.getLogger(__name__)

DEFAULT_MASSIVE_POLL_SECONDS = 15.0
MIN_MASSIVE_POLL_SECONDS = 2.0


def create_market_data_source(price_cache: PriceCache) -> MarketDataSource:
    """Create the appropriate market data source based on environment variables.

    - MASSIVE_API_KEY set and non-empty → MassiveDataSource (real market data)
    - Otherwise → SimulatorDataSource (GBM simulation)
    - MASSIVE_POLL_INTERVAL (optional, seconds, >= 2) → Massive poll interval

    Returns an unstarted source. Caller must await source.start(tickers).
    """
    api_key = os.environ.get("MASSIVE_API_KEY", "").strip()

    if api_key:
        interval = _poll_interval_from_env()
        logger.info("Market data source: Massive API (real data), poll every %.1fs", interval)
        return MassiveDataSource(api_key=api_key, price_cache=price_cache, poll_interval=interval)

    logger.info("Market data source: GBM Simulator")
    return SimulatorDataSource(price_cache=price_cache)


def _poll_interval_from_env() -> float:
    raw = os.environ.get("MASSIVE_POLL_INTERVAL", "").strip()
    if not raw:
        return DEFAULT_MASSIVE_POLL_SECONDS
    try:
        return max(float(raw), MIN_MASSIVE_POLL_SECONDS)
    except ValueError:
        logger.warning("Invalid MASSIVE_POLL_INTERVAL=%r; using %ss", raw, DEFAULT_MASSIVE_POLL_SECONDS)
        return DEFAULT_MASSIVE_POLL_SECONDS
```

**[CHANGE]** `MASSIVE_POLL_INTERVAL` is new and optional. PLAN §6 asks for "a configurable interval" for paid tiers (2-15 s), but nothing could configure it without code changes. If adopted, add it to `.env.example` (commented out) and to PLAN §5:

```bash
# Optional: Massive poll interval in seconds (default 15; paid plans can use 2-5)
# MASSIVE_POLL_INTERVAL=15
```

`python-dotenv` loads the project-root `.env` in local dev before the factory runs (§12.1). In Docker the variables come from `--env-file`.

---

## 10. SSE streaming: `stream.py`

### 10.1 Wire format

```
HTTP/1.1 200 OK
content-type: text/event-stream
cache-control: no-cache
x-accel-buffering: no

retry: 1000

data: {"AAPL": {"ticker": "AAPL", "price": 190.12, "previous_price": 190.05, "timestamp": 1765550000.5, "change": 0.07, "change_percent": 0.0368, "direction": "up"}, "GOOGL": {...}, ...}

data: {"AAPL": {...}, "GOOGL": {...}, ...}

: keepalive

```

- `retry: 1000` is sent first and tells `EventSource` to reconnect after 1 s.
- Each `data:` event holds **all** tracked tickers, keyed by ticker. The full snapshot means a client that missed events, or just connected, is immediately in sync, and a ticker that is missing from the dict has been removed. At 10-50 tickers this is about 2-8 KB per event, which is fine at 2 events/s.
- An event is sent only when `cache.version` changed. In simulator mode that is every 500 ms. In Massive mode it is once per poll.
- `: keepalive` (an SSE comment, ignored by `EventSource`) is sent after 15 s without data, so proxies and load balancers (App Runner, Render) don't close an idle stream between 15 s Massive polls.

### 10.2 Code

```python
# file: backend/app/market/stream.py
"""SSE streaming endpoint for live price updates."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncGenerator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from .cache import PriceCache

logger = logging.getLogger(__name__)

KEEPALIVE_SECONDS = 15.0


def create_stream_router(price_cache: PriceCache, interval: float = 0.5) -> APIRouter:
    """Create the SSE streaming router with a reference to the price cache.

    A new router is built on every call, so tests can create several apps
    without routes being registered twice.
    """
    router = APIRouter(prefix="/api/stream", tags=["streaming"])

    @router.get("/prices")
    async def stream_prices(request: Request) -> StreamingResponse:
        """SSE endpoint for live price updates.

        Event format:
            data: {"AAPL": {"ticker": "AAPL", "price": 190.50, ...}, ...}
        """
        return StreamingResponse(
            _generate_events(price_cache, request, interval),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",  # Disable nginx buffering if proxied
            },
        )

    return router


def format_prices_event(price_cache: PriceCache) -> str:
    """One SSE data event holding every cached ticker."""
    data = {ticker: update.to_dict() for ticker, update in price_cache.get_all().items()}
    return f"data: {json.dumps(data)}\n\n"


async def _generate_events(
    price_cache: PriceCache,
    request: Request,
    interval: float = 0.5,
) -> AsyncGenerator[str, None]:
    """Async generator that yields SSE-formatted price events.

    Sends all prices whenever the cache version changed, checking every
    `interval` seconds. Stops when the client disconnects.
    """
    # Tell the client to retry after 1 second if the connection drops
    yield "retry: 1000\n\n"

    last_version = -1
    last_sent = time.monotonic()
    client_ip = request.client.host if request.client else "unknown"
    logger.info("SSE client connected: %s", client_ip)

    try:
        while True:
            if await request.is_disconnected():
                logger.info("SSE client disconnected: %s", client_ip)
                break

            current_version = price_cache.version
            if current_version != last_version:
                last_version = current_version
                yield format_prices_event(price_cache)
                last_sent = time.monotonic()
            elif time.monotonic() - last_sent >= KEEPALIVE_SECONDS:
                yield ": keepalive\n\n"
                last_sent = time.monotonic()

            await asyncio.sleep(interval)
    except asyncio.CancelledError:
        logger.info("SSE stream cancelled for: %s", client_ip)
        raise
```

**[CHANGE]** Compared with today's `stream.py`:

1. **The router is created inside the factory.** Today a module-level `router` is reused, so a second `create_stream_router()` call (two test apps, say) registers `/prices` twice, and the first cache wins. This was finding 3.6 in `archive/MARKET_DATA_REVIEW.md`, and it is still open.
2. **An empty cache is still sent** as `data: {}`. Today an empty cache sends nothing, so a client whose last ticker was removed never learns it is gone. With `remove()` bumping the version (§4), `{}` is the correct "nothing tracked" state.
3. **Keepalive comments** (§10.1).
4. **`CancelledError` is re-raised** after logging, as asyncio expects, so server shutdown isn't delayed by a swallowed cancellation.
5. `format_prices_event()` is factored out so it can be unit-tested without an ASGI server.

### 10.3 Why poll the cache instead of an event bus?

A cache-polling generator per client is about 20 lines, has no subscriber bookkeeping and no backpressure to manage, and naturally coalesces bursts (a slow client just gets the latest state). Its cost is one integer compare per client every 500 ms. A pub/sub design (`asyncio.Queue` per client) would only pay off with many clients and sub-100 ms latency targets, and FinAlly has neither.

---

## 11. Package API: `__init__.py`

```python
# file: backend/app/market/__init__.py
"""Market data subsystem for FinAlly.

Public API:
    PriceUpdate               - Immutable price snapshot dataclass
    PriceCache                - Thread-safe in-memory price store
    MarketDataSource          - Abstract interface for data providers
    create_market_data_source - Factory that selects simulator or Massive
    create_stream_router      - FastAPI router factory for SSE endpoint
    normalize_ticker          - Canonical ticker form (strip + upper)
"""

from .cache import PriceCache
from .factory import create_market_data_source
from .interface import MarketDataSource, normalize_ticker
from .models import PriceUpdate
from .stream import create_stream_router

__all__ = [
    "PriceUpdate",
    "PriceCache",
    "MarketDataSource",
    "create_market_data_source",
    "create_stream_router",
    "normalize_ticker",
]
```

Downstream code imports only from `app.market`, never from submodules.

---

## 12. Application integration

The market package ends at the cache and the SSE router. This section shows how the rest of the backend (built by other agents) uses it. Module names such as `app.db` are suggestions. The calls into `app.market` are the contract.

### 12.1 Startup and shutdown (FastAPI lifespan)

```python
# backend/app/main.py (sketch)
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

load_dotenv(Path(__file__).resolve().parents[2] / ".env")  # project-root .env (local dev)

from app import db  # noqa: E402  (schema init, queries)
from app.market import PriceCache, create_market_data_source, create_stream_router  # noqa: E402

price_cache = PriceCache()


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()  # create tables + seed if needed (PLAN §7)
    source = create_market_data_source(price_cache)
    tracked = db.watchlist_tickers() | db.position_tickers()  # watchlist ∪ positions
    await source.start(sorted(tracked))
    app.state.price_cache = price_cache
    app.state.market = source
    # ... start the 30 s portfolio snapshot task here (reads price_cache) ...
    try:
        yield
    finally:
        await source.stop()


app = FastAPI(lifespan=lifespan)
app.include_router(create_stream_router(price_cache))
# app.include_router(portfolio_router); app.include_router(watchlist_router); ...
# Static files LAST so /api/* is not shadowed (PLAN §11):
# app.mount("/", StaticFiles(directory="static", html=True), name="static")
```

The cache is created at import time, so the SSE router can be registered before startup and the static mount can stay last. The source is created in the lifespan because it needs the database to know what to track.

Route dependencies:

```python
# backend/app/deps.py
from fastapi import Request
from app.market import MarketDataSource, PriceCache

def get_price_cache(request: Request) -> PriceCache:
    return request.app.state.price_cache

def get_market(request: Request) -> MarketDataSource:
    return request.app.state.market
```

### 12.2 Reading prices

```python
from fastapi import Depends
from app.deps import get_price_cache

@router.get("/api/watchlist")
def get_watchlist(cache: PriceCache = Depends(get_price_cache)):
    out = []
    for ticker in db.watchlist_tickers_ordered():
        u = cache.get(ticker)
        out.append({
            "ticker": ticker,
            "price": u.price if u else None,
            "previous_price": u.previous_price if u else None,
            "direction": u.direction if u else None,
        })
    return out
```

Portfolio valuation (used by `GET /api/portfolio`, the 30 s snapshot task and the LLM context):

```python
def value_positions(positions, cache: PriceCache) -> tuple[list[dict], float]:
    rows, total = [], 0.0
    for p in positions:
        price = cache.get_price(p.ticker) or p.avg_cost  # no price yet → value at cost
        mv = p.quantity * price
        pnl = (price - p.avg_cost) * p.quantity
        rows.append({
            "ticker": p.ticker, "quantity": p.quantity, "avg_cost": p.avg_cost,
            "current_price": price, "market_value": round(mv, 2),
            "unrealized_pnl": round(pnl, 2),
            "pnl_percent": round((price / p.avg_cost - 1) * 100, 2) if p.avg_cost else 0.0,
        })
        total += mv
    return rows, total
```

Falling back to `avg_cost` only matters in Massive mode, before the first successful poll. In simulator mode, every held ticker is tracked from startup and always has a price.

### 12.3 Tracked-ticker coordination (watchlist ∪ positions)

Validation and the tracking policy live in the API layer:

```python
import re
from fastapi import HTTPException
from app.market import normalize_ticker

TICKER_RE = re.compile(r"^[A-Z.]{1,6}$")

def validate_ticker(raw: str) -> str:
    ticker = normalize_ticker(raw)
    if not TICKER_RE.fullmatch(ticker):
        raise HTTPException(400, f"Invalid ticker: {raw!r}")
    return ticker


# POST /api/watchlist  {ticker}
async def add_to_watchlist(ticker: str, market: MarketDataSource, cache: PriceCache):
    ticker = validate_ticker(ticker)
    db.add_watchlist(ticker)            # INSERT OR IGNORE → idempotent
    await market.add_ticker(ticker)     # idempotent; price is cached before it returns
    return watchlist_response(cache)


# DELETE /api/watchlist/{ticker}
async def remove_from_watchlist(ticker: str, market: MarketDataSource, cache: PriceCache):
    ticker = validate_ticker(ticker)
    db.remove_watchlist(ticker)         # no-op if absent → idempotent
    if not db.has_position(ticker):     # still needed for valuation if held
        await market.remove_ticker(ticker)
    return watchlist_response(cache)


# after any SELL (manual or LLM) — see 12.4
async def after_sell(ticker: str, market: MarketDataSource):
    if not db.has_position(ticker) and not db.on_watchlist(ticker):
        await market.remove_ticker(ticker)
```

| Event | Source call |
|---|---|
| Startup | `start(watchlist ∪ positions)` |
| Watchlist add (UI or LLM) | `add_ticker(t)` (always) |
| Watchlist remove (UI or LLM) | `remove_ticker(t)` only if no position is held |
| Buy | none: the ticker must already have a price, so it is already tracked |
| Sell that closes the position | `remove_ticker(t)` only if not on the watchlist |

### 12.4 Trade execution: the fill price

```python
async def execute_trade(ticker: str, side: str, quantity: float,
                        cache: PriceCache, market: MarketDataSource) -> dict:
    ticker = validate_ticker(ticker)
    quantity = round(quantity, 4)
    if quantity <= 0:
        raise HTTPException(400, "Quantity must be greater than 0")
    price = cache.get_price(ticker)
    if price is None:
        raise HTTPException(400, f"No price for {ticker} - add it to the watchlist first")
    # ... cash / holdings checks, DB writes, snapshot (PLAN §8 Trade Rules) ...
    if side == "sell":
        await after_sell(ticker, market)
    return {"ticker": ticker, "side": side, "quantity": quantity, "price": price}
```

The fill price is read once and used for the cash check, the DB row and the response, so a tick that lands mid-trade can't make them disagree. The LLM chat flow calls this same function (catching `HTTPException` and reporting it as `status: "failed"`, `error: exc.detail`).

### 12.5 Frontend consumer (reference)

```ts
// frontend: hooks/usePriceStream.ts (sketch)
type PriceUpdate = { ticker: string; price: number; previous_price: number; timestamp: number;
                     change: number; change_percent: number; direction: "up" | "down" | "flat" };

const es = new EventSource("/api/stream/prices");
es.onopen = () => setStatus("connected");
es.onerror = () => setStatus(es.readyState === EventSource.CLOSED ? "disconnected" : "reconnecting");
es.onmessage = (e) => {
  const prices: Record<string, PriceUpdate> = JSON.parse(e.data);
  // full snapshot: replace state; tickers missing from `prices` have been removed
  // append prices[t].price to sparkline history; firstPrice[t] ??= price (for "change since load")
  // flash green/red based on prices[t].direction
};
```

---

## 13. Errors and edge cases

| Situation | Behaviour |
|---|---|
| Empty watchlist and no positions at startup | `start([])` is fine. The loops run and do nothing, and SSE sends nothing until a ticker is added |
| Ticker added twice | `add_ticker` is a no-op, with no spurious cache write |
| Ticker removed that isn't tracked | `remove_ticker` is a no-op (cache `remove` ignores unknown) |
| Remove during an in-flight Massive poll | the poll result for that ticker is dropped (§8.4 change 1) |
| Trade on an untracked ticker | 400 `"No price for XYZ - add it to the watchlist first"` |
| Massive 401 (bad key) | logged every poll and the cache stays empty, so trades fail with "No price". The fix is the key; the app doesn't crash |
| Massive free key | automatic switch to EOD prices (§8.3) |
| Massive 429 | the client retries with backoff. If it still fails, it is logged and retried next cycle. Lower the rate with `MASSIVE_POLL_INTERVAL` |
| Unknown ticker in Massive mode | absent from the snapshot response, so it never gets a price |
| Market closed (Massive) | the last trade or `prev_day` close keeps being reported, with direction `flat` |
| Simulator step raises | `logger.exception` and the loop continues |
| Price would go ≤ 0 | impossible: GBM is multiplicative (`exp(...) > 0`) and shocks are capped at -5% |
| SSE client disconnects | `is_disconnected()` ends the generator within about 500 ms |
| Server shutdown | lifespan `finally` → `source.stop()` cancels the background task. SSE generators get `CancelledError` |
| Many SSE clients | each costs one int compare per 500 ms plus a JSON dump on change. Hundreds are fine |

---

## 14. Changes from the current code

Today's code (75 passing tests) is close to this design. To bring it in line:

| # | File | Change | Why |
|---|---|---|---|
| 1 | `massive_client.py` | skip poll results for tickers no longer in `_tickers` | **bug:** a removed ticker reappears forever in the SSE stream |
| 2 | `massive_client.py` | free-tier EOD fallback via `get_grouped_daily_aggs` | **bug:** free keys get no prices at all today |
| 3 | `massive_client.py` | `prev_day` fallback; guard a missing `sip_timestamp`; normalise and dedupe tickers | overnight prices on Starter; robustness |
| 4 | `stream.py` | build the router inside `create_stream_router` | finding 3.6 of the review, still open |
| 5 | `stream.py` | send `data: {}` for an empty cache; keepalive comments; re-raise `CancelledError` | correct removal of the last ticker; proxy idle timeouts; clean shutdown |
| 6 | `cache.py` | `remove()` bumps `version`; lock around `version`; `timestamp is None` | removals reach SSE clients promptly; no-GIL safety; timestamp `0.0` is kept |
| 7 | `interface.py`, `simulator.py` | `normalize_ticker()`; the simulator normalises; `add_ticker` no-op when present; `get_price` rounds; copies params | consistent behaviour across sources |
| 8 | `seed_prices.py` | `UNKNOWN_SEED_RANGE` constant | one home for the PLAN rule |
| 9 | `factory.py` | optional `MASSIVE_POLL_INTERVAL` | PLAN §6 "configurable interval" |
| 10 | `pyproject.toml` | add `httpx` to the `dev` extra | SSE integration test |

None of these change the public API, so downstream agents can build against `app.market` today.

---

## 15. Testing

Tests live in `backend/tests/market/`. Run them with `cd backend && uv run --extra dev pytest -v`. The existing 75 tests cover models, cache, simulator math, `SimulatorDataSource`, the factory and the Massive parsing. The tests below cover the design above, including every **[CHANGE]**.

### 15.1 Cache

```python
from app.market.cache import PriceCache

def test_first_update_is_flat_then_tracks_previous():
    c = PriceCache()
    assert c.update("AAPL", 190.0).direction == "flat"
    u = c.update("AAPL", 190.5)
    assert (u.previous_price, u.direction, u.change) == (190.0, "up", 0.5)

def test_remove_bumps_version_only_when_present():
    c = PriceCache(); c.update("AAPL", 1.0)
    v = c.version
    c.remove("AAPL"); assert c.version == v + 1
    c.remove("AAPL"); assert c.version == v + 1

def test_zero_timestamp_is_kept():
    assert PriceCache().update("AAPL", 1.0, timestamp=0.0).timestamp == 0.0

def test_concurrent_writers():
    import threading
    c = PriceCache()
    def w(t): [c.update(t, 100 + i) for i in range(1000)]
    ts = [threading.Thread(target=w, args=(f"T{i}",)) for i in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert len(c) == 8 and c.version == 8000
```

### 15.2 Simulator math

```python
import numpy as np, random, math
from app.market.seed_prices import SEED_PRICES
from app.market.simulator import GBMSimulator

def test_cholesky_succeeds_for_defaults_plus_unknowns():
    sim = GBMSimulator(list(SEED_PRICES) + ["PYPL", "XYZ", "BRK.B"])
    assert sim._cholesky.shape == (13, 13)

def test_log_return_moments_match_gbm():
    np.random.seed(0); random.seed(0)
    dt = 1 / 252
    sim = GBMSimulator(["AAPL"], dt=dt, event_probability=0.0)  # daily steps: measurable moments
    logs, prev = [], sim._prices["AAPL"]
    for _ in range(20_000):
        sim.step(); cur = sim._prices["AAPL"]; logs.append(math.log(cur / prev)); prev = cur
    sigma, mu = 0.22, 0.05
    assert abs(np.std(logs) / (sigma * math.sqrt(dt)) - 1) < 0.05
    assert abs(np.mean(logs) - (mu - sigma**2 / 2) * dt) < 4 * sigma * math.sqrt(dt / 20_000)

def test_tech_pairs_correlate_more_than_tsla():
    np.random.seed(1); random.seed(1)
    sim = GBMSimulator(["AAPL", "MSFT", "TSLA"], dt=1 / 252, event_probability=0.0)
    hist = {t: [] for t in sim.get_tickers()}
    prev = dict(sim._prices)
    for _ in range(10_000):
        sim.step()
        for t in hist:
            hist[t].append(math.log(sim._prices[t] / prev[t])); prev[t] = sim._prices[t]
    corr = np.corrcoef([hist["AAPL"], hist["MSFT"], hist["TSLA"]])
    assert abs(corr[0, 1] - 0.6) < 0.05 and abs(corr[0, 2] - 0.3) < 0.05

def test_events_move_at_least_two_percent():
    random.seed(2); np.random.seed(2)
    sim = GBMSimulator(["AAPL"], event_probability=1.0)
    before = sim._prices["AAPL"]; sim.step()
    assert abs(sim._prices["AAPL"] / before - 1) > 0.019

def test_unknown_ticker_seed_range():
    sim = GBMSimulator(["ZZZZ"])
    assert 50.0 <= sim.get_price("ZZZZ") <= 300.0
```

### 15.3 SimulatorDataSource

```python
import asyncio
from app.market.cache import PriceCache
from app.market.simulator import SimulatorDataSource

async def test_start_seeds_and_ticks():
    cache = PriceCache()
    src = SimulatorDataSource(cache, update_interval=0.05)
    await src.start(["AAPL", "aapl", "MSFT"])
    assert src.get_tickers() == ["AAPL", "MSFT"] and cache.get_price("AAPL") == 190.0
    v = cache.version
    await asyncio.sleep(0.15)
    assert cache.version > v
    await src.stop(); await src.stop()          # idempotent

async def test_add_is_immediate_and_normalised_remove_clears_cache():
    cache = PriceCache(); src = SimulatorDataSource(cache, update_interval=10)
    await src.start([])
    await src.add_ticker(" tsla ")
    assert cache.get_price("TSLA") == 250.0
    v = cache.version
    await src.add_ticker("TSLA"); assert cache.version == v   # no spurious write
    await src.remove_ticker("TSLA")
    assert "TSLA" not in cache and src.get_tickers() == []
    await src.stop()
```

### 15.4 MassiveDataSource

Build snapshots with real models (`TickerSnapshot.from_dict`), never `MagicMock`. Mocks hid the `last_trade.timestamp` bug in the past.

```python
import asyncio
from unittest.mock import MagicMock, patch
from massive.exceptions import BadResponse
from massive.rest.models import GroupedDailyAgg, TickerSnapshot
from app.market.cache import PriceCache
from app.market.massive_client import MassiveDataSource, _price_of

def snap(t, p, ns=1765550000_000_000_000):
    return TickerSnapshot.from_dict({"ticker": t, "lastTrade": {"p": p, "t": ns}})

def test_price_fallback_order():
    assert _price_of(snap("A", 10.0)) == (10.0, 1765550000.0)
    s = TickerSnapshot.from_dict({"ticker": "A", "min": {"c": 9.5, "t": 1765549980000}})
    assert _price_of(s) == (9.5, 1765549980.0)
    s = TickerSnapshot.from_dict({"ticker": "A", "prevDay": {"c": 9.0}})
    assert _price_of(s)[0] == 9.0
    assert _price_of(TickerSnapshot.from_dict({"ticker": "A"})) is None

def make_source(tickers):
    src = MassiveDataSource("k", PriceCache(), poll_interval=60)
    src._tickers, src._client = list(tickers), MagicMock()
    return src

async def test_removed_ticker_is_not_resurrected():
    src = make_source(["AAPL", "TSLA"])
    loop = asyncio.get_running_loop()
    def slow_fetch(tickers):  # runs in a worker thread; the removal lands mid-poll
        asyncio.run_coroutine_threadsafe(src.remove_ticker("TSLA"), loop).result()
        return [snap("AAPL", 190.0), snap("TSLA", 250.0)]
    with patch.object(src, "_fetch_snapshots", side_effect=slow_fetch):
        await src._poll_once()
    assert src._cache.get_price("AAPL") == 190.0 and "TSLA" not in src._cache

async def test_free_plan_falls_back_to_eod():
    src = make_source(["AAPL"])
    src._client.get_snapshot_all.side_effect = BadResponse('{"status":"NOT_AUTHORIZED"}')
    src._client.get_grouped_daily_aggs.side_effect = [
        [],                                                            # weekend → empty
        [GroupedDailyAgg.from_dict({"T": "AAPL", "c": 189.5, "t": 1765486800000}),
         GroupedDailyAgg.from_dict({"T": "MSFT", "c": 420.0, "t": 1765486800000})],
    ]
    await src._poll_once()
    assert src._eod_mode and src._cache.get_price("AAPL") == 189.5
    await src.add_ticker("MSFT")                                       # served from stored EOD dict
    assert src._cache.get_price("MSFT") == 420.0
    assert src._client.get_grouped_daily_aggs.call_count == 2

async def test_other_errors_do_not_switch_mode():
    src = make_source(["AAPL"])
    src._client.get_snapshot_all.side_effect = BadResponse('{"status":"ERROR"}')
    await src._poll_once()                                             # logged, not raised
    assert not src._eod_mode and len(src._cache) == 0
```

### 15.5 Factory

```python
def test_poll_interval_env(monkeypatch):
    from app.market import PriceCache, create_market_data_source
    monkeypatch.setenv("MASSIVE_API_KEY", "k")
    monkeypatch.setenv("MASSIVE_POLL_INTERVAL", "0.5")
    assert create_market_data_source(PriceCache())._interval == 2.0   # clamped
    monkeypatch.setenv("MASSIVE_POLL_INTERVAL", "abc")
    assert create_market_data_source(PriceCache())._interval == 15.0
    monkeypatch.setenv("MASSIVE_API_KEY", "  ")
    from app.market.simulator import SimulatorDataSource
    assert isinstance(create_market_data_source(PriceCache()), SimulatorDataSource)
```

### 15.6 SSE

Unit-test the formatter and drive the generator directly with a fake request. This avoids flaky long-lived HTTP connections in tests.

```python
import json
from app.market.cache import PriceCache
from app.market.stream import _generate_events, create_stream_router, format_prices_event

class FakeRequest:
    client = None
    def __init__(self, polls_before_disconnect): self.n = polls_before_disconnect
    async def is_disconnected(self):
        self.n -= 1
        return self.n < 0

def test_format_event_has_all_tickers():
    c = PriceCache(); c.update("AAPL", 190.0); c.update("MSFT", 420.0)
    ev = format_prices_event(c)
    assert ev.startswith("data: ") and ev.endswith("\n\n")
    assert set(json.loads(ev[6:])) == {"AAPL", "MSFT"}

async def test_generator_sends_retry_then_only_on_change():
    c = PriceCache(); c.update("AAPL", 190.0)
    events = [e async for e in _generate_events(c, FakeRequest(3), interval=0)]
    assert events[0] == "retry: 1000\n\n"
    assert sum(e.startswith("data:") for e in events) == 1           # version unchanged afterwards

async def test_empty_cache_after_removal_is_published():
    c = PriceCache(); c.update("AAPL", 190.0); c.remove("AAPL")
    events = [e async for e in _generate_events(c, FakeRequest(1), interval=0)]
    assert events[1] == "data: {}\n\n"

def test_router_factory_is_independent():
    a, b = create_stream_router(PriceCache()), create_stream_router(PriceCache())
    assert a is not b and len(a.routes) == len(b.routes) == 1
```

An end-to-end check through the real HTTP stack belongs in the Playwright suite (`test/`): "prices are streaming" and "connection status is green".

### 15.7 Coverage targets

All modules ≥ 90%, except `massive_client.py` ≥ 85% (the threading glue is exercised but some log branches are not).

---

## 16. Configuration and tuning

| Knob | Where | Default | Effect |
|---|---|---|---|
| `MASSIVE_API_KEY` | env | empty | non-empty → Massive, else simulator |
| `MASSIVE_POLL_INTERVAL` | env (new, optional) | 15 s (min 2) | Massive poll cadence |
| `poll_interval` / `eod_refresh` | `MassiveDataSource(...)` | 15 s / 3600 s | poll cadence, EOD refetch cadence |
| `update_interval` | `SimulatorDataSource(...)` | 0.5 s | tick rate (keep `dt` in step with it) |
| `event_probability` | `SimulatorDataSource(...)` | 0.001 | shock frequency |
| `dt` | `GBMSimulator(...)` | 8.48e-8 | market clock speed. ×10 gives a livelier demo with the same character |
| `sigma`, `mu` | `TICKER_PARAMS` | per ticker | volatility and drift |
| correlations | `seed_prices.py` | 0.6 / 0.5 / 0.3 | sector co-movement |
| SSE `interval` | `create_stream_router(cache, interval=…)` | 0.5 s | stream check cadence |
| `KEEPALIVE_SECONDS` | `stream.py` | 15 s | idle comment cadence |

Related reference docs: `MARKET_INTERFACE.md` (API summary), `MARKET_SIMULATOR.md` (simulator rationale), `MASSIVE_API.md` (endpoint research), `MARKET_DATA_SUMMARY.md` (status of the built code).
