# Market Data Interface

The unified Python API that FinAlly uses for stock prices. One abstract source, two implementations (simulator and Massive), and one shared in-memory cache. Code lives in `backend/app/market/`. See `MASSIVE_API.md` for the API details behind the Massive implementation and `MARKET_SIMULATOR.md` for the simulator.

## 1. Design

```
                 create_market_data_source(cache)
                  MASSIVE_API_KEY set? ──yes──> MassiveDataSource  (REST poll, 15s)
                                       └─no───> SimulatorDataSource (GBM, 500ms)
                                                   │ writes
                                                   ▼
                                              PriceCache  (latest PriceUpdate per ticker)
                                                   │ reads
                ┌──────────────────────────────────┼─────────────────────────┐
         SSE /api/stream/prices          portfolio valuation           trade execution
```

Principles:
- **Push, don't pull.** A source writes to the cache on its own schedule. Consumers never call the source for a price; they read the cache.
- **One interface.** Downstream code knows only `MarketDataSource` and `PriceCache`, never which implementation runs.
- **Selection by environment.** A non-empty `MASSIVE_API_KEY` selects Massive; otherwise the simulator is used.
- **Same output.** Both sources produce identical `PriceUpdate` objects, so the SSE payload is the same in both modes.

## 2. Public API

```python
from app.market import (
    PriceUpdate,                # immutable price snapshot
    PriceCache,                 # thread-safe latest-price store
    MarketDataSource,           # abstract source
    create_market_data_source,  # env-driven factory
    create_stream_router,       # FastAPI SSE router factory
)
```

### PriceUpdate (`models.py`)

```python
@dataclass(frozen=True, slots=True)
class PriceUpdate:
    ticker: str
    price: float            # rounded to 2 dp
    previous_price: float   # price from the previous tick (equals price on the first tick)
    timestamp: float        # Unix seconds

    change: float           # property: price - previous_price
    change_percent: float   # property: % vs previous tick
    direction: str          # property: "up" | "down" | "flat"
    def to_dict(self) -> dict  # the SSE / JSON shape from PLAN.md section 6
```

### PriceCache (`cache.py`)

```python
class PriceCache:
    def update(self, ticker: str, price: float, timestamp: float | None = None) -> PriceUpdate
    def get(self, ticker: str) -> PriceUpdate | None
    def get_price(self, ticker: str) -> float | None
    def get_all(self) -> dict[str, PriceUpdate]   # shallow copy
    def remove(self, ticker: str) -> None
    version: int                                  # bumped on every update (SSE change detection)
    __contains__, __len__
```

`update()` derives `previous_price` from the cached entry, so sources only supply `(ticker, price, timestamp)`. A `threading.Lock` makes it safe to write from `asyncio.to_thread` workers.

### MarketDataSource (`interface.py`)

```python
class MarketDataSource(ABC):
    async def start(self, tickers: list[str]) -> None   # once; seeds the cache, starts the background task
    async def stop(self) -> None                        # idempotent; cancels the task
    async def add_ticker(self, ticker: str) -> None     # no-op if present; must give the ticker a price right away
    async def remove_ticker(self, ticker: str) -> None  # no-op if absent; also removes it from the cache
    def get_tickers(self) -> list[str]
```

### Factory (`factory.py`)

```python
def create_market_data_source(price_cache: PriceCache) -> MarketDataSource:
    api_key = os.environ.get("MASSIVE_API_KEY", "").strip()
    if api_key:
        return MassiveDataSource(api_key=api_key, price_cache=price_cache)
    return SimulatorDataSource(price_cache=price_cache)
```

## 3. Implementations

| | SimulatorDataSource | MassiveDataSource |
|---|---|---|
| Update cadence | 500 ms | 15 s default (`poll_interval`) |
| Work per cycle | `GBMSimulator.step()` (in-process) | one `get_snapshot_all(STOCKS, tickers)` call in `asyncio.to_thread` |
| Cache seeding on `start` | seed prices | immediate first poll |
| `add_ticker` | price available immediately | one-ticker poll, so the price is available immediately |
| Unknown tickers | random seed price ($50 to $300) | no price (not validated; out of scope) |
| Failure handling | log and continue | log and continue (401, 429, network); retry next cycle |

Massive price extraction per snapshot (`massive_client.py`; see `MASSIVE_API.md` section 9):

```python
def _price_of(snap) -> tuple[float, float] | None:
    """Return (price, unix_seconds) from a TickerSnapshot, or None if unpriced."""
    trade = snap.last_trade
    if trade and trade.price:
        return trade.price, trade.sip_timestamp / 1e9   # nanoseconds
    for bar in (snap.min, snap.day):                    # plans without last-trade access
        if bar and bar.close:
            return bar.close, (bar.timestamp or time.time() * 1000) / 1000   # milliseconds
    return None
```

## 4. App integration (FastAPI lifespan)

The tracked set is **watchlist ∪ held positions** (PLAN.md section 6).

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    cache = PriceCache()
    source = create_market_data_source(cache)
    await source.start(sorted(db.watchlist_tickers() | db.position_tickers()))
    app.state.price_cache = cache
    app.state.market = source
    app.include_router(create_stream_router(cache))
    yield
    await source.stop()
```

Ticker lifecycle rules for the API layer:

```python
# POST /api/watchlist
await market.add_ticker(ticker)                  # idempotent

# DELETE /api/watchlist/{ticker}
if not db.has_position(ticker):
    await market.remove_ticker(ticker)

# after a sell that closes a position
if not db.on_watchlist(ticker):
    await market.remove_ticker(ticker)

# trade execution
price = cache.get_price(ticker)
if price is None:
    raise HTTPException(400, f"No price for {ticker} - add it to the watchlist first")
```

## 5. SSE (`stream.py`)

`create_stream_router(cache)` exposes `GET /api/stream/prices`. It first sends `retry: 1000`, then every 500 ms checks `cache.version` and, when it changed, sends one `data:` event with `{ticker: PriceUpdate.to_dict()}` for all tracked tickers. It stops when the client disconnects.

## 6. Change log and open items

Done (2026-12-13):
1. **Massive timestamp bug fixed.** `massive_client.py` used `snap.last_trade.timestamp / 1000.0`, which does not exist on the real model, so every snapshot was skipped. It now uses `_price_of()` above. `tests/market/test_massive.py` builds snapshots with `TickerSnapshot.from_dict({...})` so tests use the real model.
2. **`MassiveDataSource.add_ticker` seeds the cache immediately** with a one-ticker poll.

Open:
3. **Optional free-tier fallback.** If the snapshot call returns `NOT_AUTHORIZED` (Basic plan), switch to one `get_grouped_daily_aggs(last_trading_day)` call per poll for EOD prices. Leave this out unless a free-key user needs it.

## 7. Testing

- Both sources: start, add, remove and stop against a real `PriceCache`; `get_tickers()` reflects changes; `remove_ticker` clears the cache.
- Simulator: see `MARKET_SIMULATOR.md`.
- Massive: patch `RESTClient.get_snapshot_all` to return real `TickerSnapshot.from_dict(...)` objects; check price, timestamp in seconds, fallback to `day.close`, and that an exception during a poll leaves the loop running.
- Factory: an empty or whitespace key selects the simulator; a set key selects Massive.
