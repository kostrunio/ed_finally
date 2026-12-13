# Market Simulator

The default price source when `MASSIVE_API_KEY` is not set. It produces realistic, correlated, occasionally dramatic price movement in-process, with no network access. It implements `MarketDataSource` (see `MARKET_INTERFACE.md`).

Code: `backend/app/market/simulator.py` and `backend/app/market/seed_prices.py`.

## 1. Approach

**Geometric Brownian Motion (GBM)**, the standard model behind Black-Scholes. Prices stay positive, moves scale with price, and per-ticker drift and volatility come out as realistic personalities.

```
S(t+dt) = S(t) * exp((mu - sigma^2 / 2) * dt + sigma * sqrt(dt) * Z)
```

| Symbol | Meaning |
|---|---|
| `mu` | annualized drift (expected return), e.g. 0.05 |
| `sigma` | annualized volatility, e.g. 0.22 for AAPL, 0.50 for TSLA |
| `dt` | tick length as a fraction of a trading year |
| `Z` | standard normal draw, **correlated** across tickers |

**Time step.** A trading year is 252 days × 6.5 h × 3600 s = 5,896,800 s. A 500 ms tick gives `dt = 0.5 / 5,896,800 ≈ 8.48e-8`. Per-tick standard deviation is `sigma * sqrt(dt)`: about 0.006% for AAPL (around 1 cent). The movement is small but visible, so prices flash on most ticks and drift naturally over minutes.

**Correlation.** Real stocks move together by sector. Independent draws `z ~ N(0, I)` are turned into correlated draws `Z = L @ z`, where `L` is the Cholesky factor of the correlation matrix `C = L Lᵀ`.

| Pair | ρ |
|---|---|
| Tech with tech (AAPL, GOOGL, MSFT, AMZN, META, NVDA, NFLX) | 0.6 |
| Finance with finance (JPM, V) | 0.5 |
| TSLA with anything | 0.3 |
| Cross-sector or unknown tickers | 0.3 |

All off-diagonal values lie in [0.3, 0.6] with a block structure, so `C` stays positive definite and Cholesky always succeeds.

**Random events.** For drama: each tick, each ticker has probability `p = 0.001` of a shock of ±(2% to 5%), applied multiplicatively after the GBM step. With 10 tickers at 2 ticks/s that is roughly one event every 50 s across the watchlist.

## 2. Seed data (`seed_prices.py`)

```python
SEED_PRICES = {"AAPL": 190.0, "GOOGL": 175.0, "MSFT": 420.0, "AMZN": 185.0, "TSLA": 250.0,
               "NVDA": 800.0, "META": 500.0, "JPM": 195.0, "V": 280.0, "NFLX": 600.0}

TICKER_PARAMS = {"AAPL": {"sigma": 0.22, "mu": 0.05}, "TSLA": {"sigma": 0.50, "mu": 0.03},
                 "NVDA": {"sigma": 0.40, "mu": 0.08}, "JPM": {"sigma": 0.18, "mu": 0.04}, ...}
DEFAULT_PARAMS = {"sigma": 0.25, "mu": 0.05}   # dynamically added tickers

CORRELATION_GROUPS = {"tech": {...}, "finance": {"JPM", "V"}}
INTRA_TECH_CORR, INTRA_FINANCE_CORR, CROSS_GROUP_CORR, TSLA_CORR = 0.6, 0.5, 0.3, 0.3
```

Unknown tickers (any valid symbol a user adds) start at a random price between $50 and $300 and use `DEFAULT_PARAMS`.

## 3. Code structure

Two classes with separate jobs: pure math, and async plumbing.

### `GBMSimulator`: pure, synchronous, testable

```python
class GBMSimulator:
    TRADING_SECONDS_PER_YEAR = 252 * 6.5 * 3600
    DEFAULT_DT = 0.5 / TRADING_SECONDS_PER_YEAR

    def __init__(self, tickers: list[str], dt=DEFAULT_DT, event_probability=0.001): ...
    def step(self) -> dict[str, float]          # advance all tickers one tick, return rounded prices
    def add_ticker(self, ticker: str) -> None   # seed price/params, rebuild Cholesky
    def remove_ticker(self, ticker: str) -> None
    def get_price(self, ticker: str) -> float | None
    def get_tickers(self) -> list[str]
```

State: `_tickers` (ordered list matching the matrix rows), `_prices` (full precision, rounded only on output), `_params`, `_cholesky`.

Hot path (`step`), once per 500 ms:

```python
z = np.random.standard_normal(n)
z = self._cholesky @ z if self._cholesky is not None else z
for i, t in enumerate(self._tickers):
    mu, sigma = self._params[t]["mu"], self._params[t]["sigma"]
    self._prices[t] *= math.exp((mu - 0.5 * sigma**2) * self._dt + sigma * math.sqrt(self._dt) * z[i])
    if random.random() < self._event_prob:
        self._prices[t] *= 1 + random.choice([-1, 1]) * random.uniform(0.02, 0.05)
```

The Cholesky factor is rebuilt only when tickers change (O(n³) for n < 50, negligible), never per tick. With one ticker it is `None`.

### `SimulatorDataSource`: async adapter to the interface

```python
class SimulatorDataSource(MarketDataSource):
    def __init__(self, price_cache, update_interval=0.5, event_probability=0.001): ...
    async def start(tickers)   # build GBMSimulator, seed cache with initial prices, start task
    async def stop()           # cancel task
    async def add_ticker(t)    # sim.add_ticker + immediate cache.update -> price right away
    async def remove_ticker(t) # sim.remove_ticker + cache.remove
    def get_tickers()

    async def _run_loop(self):
        while True:
            try:
                for ticker, price in self._sim.step().items():
                    self._cache.update(ticker, price)
            except Exception:
                logger.exception("Simulator step failed")
            await asyncio.sleep(self._interval)
```

The step is microseconds of NumPy work, so it runs directly on the event loop with no thread. A failed step is logged and the loop continues, so the stream never dies.

## 4. Behaviour summary

- Starts at seed prices; the first cache entry for each ticker is `flat` (`previous_price == price`)
- Updates every tracked ticker every 500 ms, so the SSE stream emits every tick
- Tech names visibly move together; TSLA wanders on its own; JPM and V are calm
- Roughly every minute some ticker jumps 2 to 5%
- State is in memory only: a restart returns to seed prices (fine for a demo; the portfolio is valued at whatever the current price is)

## 5. Testing

Deterministic tests seed `np.random.seed(...)` and `random.seed(...)`.

- `step()` returns all tickers, prices > 0, rounded to 2 dp
- With `event_probability=0`, the mean log-return over many steps is about `(mu - sigma²/2)·dt` and the std is about `sigma·sqrt(dt)`
- With `event_probability=1`, every tick moves at least 2% minus GBM noise
- Correlation: the empirical correlation of tech pairs over ~10k steps is about 0.6, and TSLA pairs about 0.3
- `add_ticker` and `remove_ticker` keep the Cholesky matrix shape equal to the ticker count; unknown tickers get a $50 to $300 seed
- `SimulatorDataSource`: `start` seeds the cache; the cache `version` advances after `interval`; `add_ticker` gives a price immediately; `stop` is idempotent

Visual check: `cd backend && uv run market_data_demo.py`.

## 6. Tuning knobs

| Knob | Where | Effect |
|---|---|---|
| `update_interval` | `SimulatorDataSource` | tick rate (keep `dt` consistent if changed) |
| `event_probability` | `SimulatorDataSource` | frequency of shocks |
| `sigma` / `mu` | `TICKER_PARAMS` | per-ticker volatility and drift |
| correlation constants | `seed_prices.py` | how tightly sectors move together |

For a livelier demo, scale `dt` up (e.g. ×10) rather than changing `sigma`: it speeds up the "market clock" uniformly.
