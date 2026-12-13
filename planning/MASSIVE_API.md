# Massive API (formerly Polygon.io): Stock Prices Reference

Reference for getting real-time and end-of-day (EOD) US stock prices for several tickers from Massive. Researched 2026-12-13 against the official docs (`massive.com/docs/rest`) and the `massive` Python client source (`github.com/massive-com/client-python`).

## 1. Basics

| Item | Value |
|---|---|
| Base URL | `https://api.massive.com` (legacy `api.polygon.io` keys still work) |
| Auth (query) | `?apiKey=YOUR_KEY` |
| Auth (header) | `Authorization: Bearer YOUR_KEY` |
| Python package | `massive` (PyPI), `from massive import RESTClient` |
| Env var | `MASSIVE_API_KEY` (the client's default; read **at import time**) |
| Client style | Synchronous (urllib3). Run it in `asyncio.to_thread` from async code |
| Built-in retries | 3 retries with backoff on 413, 429, 499, 500, 502, 503, 504; a final non-200 raises `BadResponse` |
| Timestamps | Aggregates use Unix **milliseconds**; trades use Unix **nanoseconds** (`sip_timestamp`) |
| Tickers | Case-sensitive: always send uppercase |

Project pin: `massive>=1.0.0` (2.2.0 installed in `backend/.venv`; latest on PyPI is 2.14.0).

## 2. Plans and what they unlock

From each endpoint's docs page ("Plans" table):

| Endpoint | Basic (free) | Starter | Developer | Advanced |
|---|---|---|---|---|
| Full market / multi-ticker snapshot `/v2/snapshot/...` | no | 15-min delayed | 15-min delayed | real-time |
| Unified snapshot `/v3/snapshot` | no | 15-min delayed | 15-min delayed | real-time |
| Last trade `/v2/last/trade/{t}` | no | no | 15-min delayed | real-time |
| Previous day bar `/v2/aggs/ticker/{t}/prev` | EOD | 15-min delayed | 15-min delayed | real-time |
| Grouped daily `/v2/aggs/grouped/.../{date}` | EOD | 15-min delayed | 15-min delayed | real-time |
| History depth | 2 years | 5 years | 10 years | all |

Rate limits: Basic is **5 requests/minute**. Paid plans are effectively unlimited, but keep polling at 2 seconds or more.

**Key consequence:** the free Basic plan has **no snapshot access**. The free tier can only get EOD prices: grouped daily (whole market, one call) or previous close (one ticker per call). Live-ish prices need Starter (15-min delayed) or Advanced (real-time).

## 3. Multi-ticker live prices: Full Market Snapshot (recommended)

`GET /v2/snapshot/locale/us/markets/stocks/tickers?tickers=AAPL,MSFT,TSLA`

- `tickers`: comma-separated, case-sensitive. Omit it for the whole market (10,000+ tickers)
- `include_otc`: bool, default false
- Data is cleared daily before the overnight session (9:00 PM ET) and repopulates as trading resumes

Response (trimmed):

```json
{
  "status": "OK",
  "count": 1,
  "tickers": [{
    "ticker": "AAPL",
    "todaysChange": 0.98,
    "todaysChangePerc": 0.82,
    "updated": 1765550000123456789,
    "day":     {"o": 119.6, "h": 120.5, "l": 119.1, "c": 120.47, "v": 28727868, "vw": 119.9},
    "prevDay": {"o": 117.2, "h": 119.6, "l": 116.9, "c": 119.49, "v": 110597265, "vw": 118.4},
    "min":     {"o": 120.4, "h": 120.5, "l": 120.4, "c": 120.47, "v": 270796, "t": 1765549980000},
    "lastTrade": {"p": 120.47, "s": 100, "t": 1765550000123456789, "x": 4},
    "lastQuote": {"P": 120.48, "S": 4, "p": 120.46, "s": 8, "t": 1765550000120000000}
  }]
}
```

### Python

```python
from massive import RESTClient
from massive.rest.models import SnapshotMarketType

client = RESTClient(api_key="...")  # or rely on MASSIVE_API_KEY
snaps = client.get_snapshot_all(
    market_type=SnapshotMarketType.STOCKS,
    tickers=["AAPL", "MSFT", "TSLA"],
)
for s in snaps:
    price = s.last_trade.price if s.last_trade and s.last_trade.price else s.day.close
    ts_seconds = s.last_trade.sip_timestamp / 1e9  # nanoseconds -> seconds
    print(s.ticker, price, s.prev_day.close, s.todays_change_percent)
```

`TickerSnapshot` attributes: `ticker`, `day`, `prev_day`, `min`, `last_trade`, `last_quote`, `todays_change`, `todays_change_percent`, `updated`, `fair_market_value`.
- `day`, `prev_day`: `Agg` objects (`open`, `high`, `low`, `close`, `volume`, `vwap`, `timestamp`)
- `last_trade`: `LastTrade` objects (`price`, `size`, `sip_timestamp`, `participant_timestamp`, `exchange`, ...). **There is no `last_trade.timestamp`**
- On Starter, `lastTrade` is not included, so fall back to `min.close` or `day.close`

## 4. Multi-ticker alternative: Unified Snapshot

`GET /v3/snapshot?ticker.any_of=AAPL,MSFT&limit=250`

- Maximum 250 tickers per request; 251 returns HTTP 400
- Unknown tickers come back as rows with `"error": "NOT_FOUND"` instead of being dropped. This is useful for ticker validation
- Paginated via `next_url`; `limit` defaults to 10, so set it to 250

```python
for s in client.list_universal_snapshots(ticker_any_of=["AAPL", "MSFT", "ZZZZ"], limit=250):
    if s.error:
        print(s.ticker, "invalid:", s.message)
    else:
        print(s.ticker, s.last_trade.price if s.last_trade else s.session.close)
```

Fields per result: `ticker`, `type`, `market_status`, `session` (`open`, `high`, `low`, `close`, `previous_close`, `change`, `change_percent`, `volume`), `last_trade` (`price`, `sip_timestamp`), `last_quote`, `error`, `message`.

## 5. Single ticker: snapshot and last trade

```python
snap = client.get_snapshot_ticker(SnapshotMarketType.STOCKS, "AAPL")  # Starter+
trade = client.get_last_trade("AAPL")                                 # Developer+
print(snap.last_trade.price, trade.price, trade.sip_timestamp)
```

REST: `GET /v2/snapshot/locale/us/markets/stocks/tickers/AAPL` and `GET /v2/last/trade/AAPL`. The latter returns `{"results": {"T": "AAPL", "p": 129.84, "s": 25, "t": 1617901342969834000, ...}}`. Avoid both for a watchlist: they cost one call per ticker.

## 6. End-of-day prices

### Grouped daily: all tickers for one date (best for multi-ticker EOD, free tier)

`GET /v2/aggs/grouped/locale/us/market/stocks/2026-12-11?adjusted=true`

```json
{"status": "OK", "resultsCount": 11000, "adjusted": true,
 "results": [{"T": "AAPL", "o": 189.1, "h": 191.0, "l": 188.4, "c": 190.12, "v": 51234567, "vw": 189.9, "t": 1765486800000, "n": 612345}]}
```

```python
watch = {"AAPL", "MSFT", "TSLA"}
bars = client.get_grouped_daily_aggs("2026-12-11", adjusted=True)
eod = {b.ticker: b.close for b in bars if b.ticker in watch}
```

One call covers the whole market, so filter locally. A weekend or holiday date returns no results: step back to the previous trading day.

### Previous close (one ticker per call)

`GET /v2/aggs/ticker/AAPL/prev`

```python
prev = client.get_previous_close_agg("AAPL")
print(prev.close, prev.timestamp)  # timestamp in ms
```

`PreviousCloseAgg` attributes: `ticker`, `open`, `high`, `low`, `close`, `volume`, `vwap`, `timestamp`. The raw response puts these in `results[0]`.

### Daily open/close and historical bars

```python
day = client.get_daily_open_close_agg("AAPL", "2026-12-11")  # open, close, pre_market, after_hours
bars = client.get_aggs("AAPL", 1, "day", "2026-11-01", "2026-12-11")  # list[Agg]
```

REST: `GET /v1/open-close/{ticker}/{date}` and `GET /v2/aggs/ticker/{ticker}/range/{multiplier}/{timespan}/{from}/{to}`.

## 7. Plain HTTP example (no SDK)

```python
import httpx

r = httpx.get(
    "https://api.massive.com/v2/snapshot/locale/us/markets/stocks/tickers",
    params={"tickers": "AAPL,MSFT"},
    headers={"Authorization": f"Bearer {api_key}"},
    timeout=10,
)
r.raise_for_status()
prices = {t["ticker"]: t["lastTrade"]["p"] for t in r.json()["tickers"]}
```

## 8. Errors

| Status | Meaning | Handling |
|---|---|---|
| 401 | Bad or missing key | Log and keep going; do not crash the poller |
| 403 / `NOT_AUTHORIZED` | Endpoint not in plan (e.g. snapshot on Basic) | Fall back to EOD (grouped daily) |
| 429 | Rate limited | The client retries; poll less often |
| 400 | e.g. more than 250 tickers in `/v3/snapshot` | Batch requests |

## 9. Recommendations for FinAlly

1. **Live polling:** one `get_snapshot_all(STOCKS, tickers=[...])` call per cycle. Price comes from `last_trade.price`, falling back to `min.close`, then `day.close`. Timestamp is `last_trade.sip_timestamp / 1e9`.
2. **Interval:** 15 s default (safe for any plan's limits); 2 to 5 s on paid plans.
3. **Free (Basic) key:** snapshots are refused. Use one `get_grouped_daily_aggs(last_trading_day)` call for EOD prices of all tickers. Prices are then static for the day, which is the honest behaviour of a free key.
4. **Use real models in tests.** The real `LastTrade` has no `timestamp` attribute (verified with `massive` 2.2.0). An earlier version of `massive_client.py` read it, so every snapshot was skipped in Massive mode, and `MagicMock` snapshots hid this. Fixed 2026-12-13: the code reads `sip_timestamp / 1e9`, and the tests build snapshots with `TickerSnapshot.from_dict(...)`.
