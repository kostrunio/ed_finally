# Market Data Backend — Code Review

Reviewed: `backend/app/market/*` (8 modules) and `backend/tests/market/*`, against `planning/PLAN.md` and the other docs in `planning/`.
(An earlier review exists in `planning/archive/MARKET_DATA_REVIEW.md`. This one is a fresh pass.)

## Test results

Run in a fresh venv (`uv` was not installed on the runner, so I used `pip install -e '.[dev]'` on Python 3.14.4; the project targets 3.12).

| Check | Result |
|---|---|
| `pytest` | **75 passed**, 0 failed, 150 warnings |
| `pytest --cov=app` | **91% total** |
| `ruff check .` | All checks passed |

Coverage by module: `cache`, `factory`, `interface`, `models` and `seed_prices` are 100%. `simulator` is 98%, `massive_client` 94%, and **`stream.py` only 33%**.

`MARKET_DATA_SUMMARY.md` is stale. It says 73 tests and 84% coverage, with `massive_client` at 56%. The actual figures are 75 tests and 91%, with `massive_client` at 94%.

Warnings: `tests/conftest.py` overrides the `event_loop_policy` fixture. That is deprecated in pytest-asyncio and uses `asyncio.DefaultEventLoopPolicy`, which is slated for removal in Python 3.16. Remove the override, since `asyncio_mode = "auto"` already works without it.

## Overall assessment

The design is sound and matches PLAN.md: a strategy-pattern ABC, a shared `PriceCache`, a GBM simulator with Cholesky-correlated moves, a Massive REST poller, and an SSE endpoint that sends one event with all tickers. The code is readable and well documented, and the unit tests are good. I found no blocking defects in the simulator or cache logic. The issues are mainly in `stream.py` (the least tested module) and in edge cases that will matter once the portfolio and watchlist routes are wired in.

## Findings

### Should fix

1. **Module-level `router` in `stream.py:15` is shared across calls to `create_stream_router`.**
   The route is registered on a global `APIRouter` each time the factory runs. A second call, for example in tests or an app factory, adds a duplicate `/prices` route. The first registration wins, so it stays bound to the *first* `PriceCache`. Create the `APIRouter` inside the factory.

2. **Removed tickers are not pushed to clients (`cache.py` `remove`, `stream.py:77`).**
   `PriceCache.remove()` does not bump `_version`, so SSE sees no change.
   - In simulator mode the next tick (500 ms) hides this.
   - In Massive mode with a 15 s poll interval, a removed ticker stays in the client's data for up to 15 s.
   - If the last ticker is removed, `if prices:` suppresses the event entirely, and the client never learns the cache is empty.
   Bump the version in `remove()`. Decide whether to emit `data: {}` when the cache is empty.

3. **`stream.py` swallows `CancelledError` (line 85).**
   The handler logs and exits normally. Re-raise it after logging, otherwise server shutdown semantics get murky.

4. **Race in `MassiveDataSource` between `remove_ticker` and an in-flight poll.**
   `_poll_once` runs the fetch in a thread. If `remove_ticker` runs during the fetch, the poll then writes the removed ticker back into the cache. The ticker then reappears in SSE and in portfolio valuation. Filter results against `self._tickers` before writing. The simulator does not have this problem, because `step()` is synchronous.

5. **`stream.py` is effectively untested (33%).**
   Missing: the `retry: 1000` first event, the data event shape, no event when the version is unchanged, and a clean exit on disconnect. These are the spec's SSE contract. Add tests with a fake `Request`, or `httpx` against the app.

### Should consider

6. **Ticker normalisation is inconsistent.**
   `MassiveDataSource.add_ticker/remove_ticker` uppercase and strip, but `start()`, `SimulatorDataSource.add_ticker/remove_ticker` and `PriceCache` do not. PLAN.md requires uppercase tickers matching `^[A-Z.]{1,6}$`. Validation belongs in the API layer, but `add_ticker("aapl")` in simulator mode would currently create a second, unseeded ticker with a random price.

7. **`tickers or self._tickers` in `massive_client.py:98` (`_poll_once`).**
   An explicit empty list falls back to polling everything. This is harmless today but surprising. Use `if tickers is None`.

8. **`SimulatorDataSource.add_ticker` silently does nothing before `start()` (`if self._sim:`).**
   The ticker is dropped with no log line or error. Consider raising or logging a warning.

9. **`PriceCache.update` uses `timestamp or time.time()` (line 28).**
   A timestamp of `0.0` is treated as missing. Use `if timestamp is None`.

10. **`PriceCache.version` is read without the lock.**
    This is fine in CPython (an int read is atomic), but it is inconsistent with the rest of the class. Add a comment or take the lock.

11. **Massive error handling.**
    - A bad key (401) or rate limit (429) logs an `ERROR` every poll with only `str(e)` and no traceback.
    - There is no backoff.
    - A persistently failing source leaves the cache empty or stale with no signal to the UI.
    Consider `logger.exception`, a failure counter, and exponential backoff on 429.

12. **Massive timestamps and "previous price" semantics.**
    `change` and `direction` are relative to the previous *poll*. With 15 s polling and a stale `last_trade` outside market hours, many updates will be `flat`. The price flash animations will rarely fire in Massive mode. This is acceptable, but document it.
    `snap.ticker` may also be `None` for odd responses. The `_price_of` helper is well handled otherwise.

13. **Simulator realism and test determinism.**
    - Unknown tickers get `random.uniform(50, 300)` from the global RNG (this matches PLAN.md).
    - `step()` uses the global `np.random` and `random`. Accept an optional seed or `Generator`, to make the statistical tests reproducible.
    - `dt` is fixed at 0.5 s of trading time even if `update_interval` is changed.

14. **`PriceCache.update` rounds `previous_price` as well as `price`.**
    This is fine, but it means sub-cent moves in the simulator can show as `flat`. Because `dt` is tiny, a large share of ticks may be `flat` for low-priced or low-volatility tickers, which weakens the flash effect. Check this visually once the frontend exists.

### Nits

- `seed_prices.py`: `CORRELATION_GROUPS["tech"]` contains TSLA, which `_pairwise_correlation` then special-cases. Remove TSLA from the set or comment on it.
- `interface.py` says `start()` twice is undefined. Guarding against it (cancel the old task) is cheap.
- `stream.py` logs `Connection: keep-alive` headers, which are unnecessary under HTTP/2 and harmless under HTTP/1.1.
- `SimulatorDataSource._run_loop` sleeps after the step, so the interval drifts slightly. This is fine at 500 ms.
- Docs: `MARKET_DATA_SUMMARY.md` test counts and coverage need updating. `planning/` and `planning/archive/` both hold copies of the design docs, so it is unclear which is canonical.
- The `/api/stream` router exists, but no FastAPI app, lifespan or DB code exists yet. Nothing yet wires up `create_stream_router` or `create_market_data_source`, and `backend/CLAUDE.md` and the README should say so.

## Spec conformance (PLAN.md §6)

| Requirement | Status |
|---|---|
| Same interface for simulator and Massive | ✅ |
| GBM, ~500 ms, correlated, random 2–5% events | ✅ |
| Seed prices; unknown tickers $50–$300 | ✅ |
| Massive REST polling, 15 s default | ✅ |
| `add_ticker` seeds the cache immediately | ✅ (both sources) |
| Cache holds price, previous price, timestamp | ✅ |
| SSE: `retry: 1000` first, then one dict event of all tickers | ✅ (untested) |
| `change`, `change_percent`, `direction` vs. previous tick | ✅ |
| "`remove_ticker()` only if no position is held" | ⏳ Belongs to the future portfolio and watchlist layer. The data source removes unconditionally, so the caller must enforce it. |

## Suggested next steps

1. Fix items 1–4 (small changes).
2. Add SSE tests (item 5), plus a Massive remove-during-poll test.
3. Update `MARKET_DATA_SUMMARY.md` numbers.
4. Drop the conftest event-loop-policy override.
