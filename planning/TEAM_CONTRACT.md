# Team Contract

Shared agreement for the agent team. PLAN.md is the spec; this file fixes ownership and the
interfaces between modules so agents can work in parallel. If you must change an interface,
message the affected teammates and update this file.

## Team and ownership

| Agent name | Role | Owns |
|---|---|---|
| `db-engineer` | Database Engineer | `backend/app/db/`, `backend/tests/db/`, `db/.gitkeep` |
| `backend-engineer` | Backend API Engineer | `backend/app/main.py`, `backend/app/context.py`, `backend/app/portfolio.py`, `backend/app/watchlist.py`, `backend/app/routes/`, `backend/app/snapshots.py`, `backend/tests/api/`, `backend/tests/test_portfolio.py`, `backend/tests/test_watchlist.py` |
| `llm-engineer` | LLM Engineer | `backend/app/llm/`, `backend/tests/llm/` |
| `frontend-engineer` | Frontend Engineer | `frontend/` |
| `devops-engineer` | DevOps Engineer | `Dockerfile`, `.dockerignore`, `scripts/`, `.env.example`, root `README.md` run instructions |
| `integration-tester` | Integration Tester | `test/` |

`backend/app/market/` is finished; do not change it without a reason reported to the team.
Only edit files you own. Need a change elsewhere? Message the owner with SendMessage.
`backend/pyproject.toml` / `uv.lock`: change only via `uv add <pkg>` (run from `backend/`).
Do not commit to git; the lead handles that.

## Local ports (avoid collisions)

- 8000: reserved for the Docker container (devops-engineer, integration-tester)
- 8001: backend-engineer / llm-engineer manual runs of uvicorn
- 8002 + 3000: frontend-engineer (backend on 8002, `next dev` on 3000)

## Backend interfaces (Python)

### `app/db/` (db-engineer) - stdlib `sqlite3`, functions take an open connection

```python
def get_db_path() -> str            # env DB_PATH, else <project-root>/db/finally.db
def connect(db_path: str) -> sqlite3.Connection   # row_factory=sqlite3.Row, creates parent dir
def init_db(db_path: str) -> None   # create tables if missing + seed defaults (idempotent)

def get_cash(conn, user_id="default") -> float
def set_cash(conn, cash: float, user_id="default") -> None
def get_watchlist(conn, user_id="default") -> list[str]            # ordered by added_at
def add_watchlist_ticker(conn, ticker, user_id="default") -> None  # idempotent
def remove_watchlist_ticker(conn, ticker, user_id="default") -> None  # idempotent
def get_positions(conn, user_id="default") -> list[dict]           # ticker, quantity, avg_cost, updated_at
def get_position(conn, ticker, user_id="default") -> dict | None
def upsert_position(conn, ticker, quantity, avg_cost, user_id="default") -> None
def delete_position(conn, ticker, user_id="default") -> None
def insert_trade(conn, ticker, side, quantity, price, user_id="default") -> dict
def insert_snapshot(conn, total_value, user_id="default") -> None
def get_snapshots(conn, user_id="default") -> list[dict]           # total_value, recorded_at, oldest first
def insert_chat_message(conn, role, content, actions: dict | None = None, user_id="default") -> None
def get_recent_chat_messages(conn, limit=10, user_id="default") -> list[dict]  # role, content, actions; oldest first
```

All exported from `app.db`. Timestamps are ISO-8601 UTC strings ending in `Z`. Repository
functions commit their own writes. Schema/seed per PLAN.md section 7.

### `app/context.py` (backend-engineer)

```python
@dataclass
class AppContext:
    db_path: str
    cache: PriceCache
    source: MarketDataSource
```

### `app/portfolio.py` and `app/watchlist.py` (backend-engineer)

```python
class TradeError(Exception): ...    # message is the user-facing error, e.g. "Insufficient cash"

def execute_trade(ctx, ticker: str, side: str, quantity: float) -> dict
    # PLAN.md "Trade Rules"; returns {"ticker","side","quantity","price"}; raises TradeError
    # also records a snapshot; removes ticker from the data source after a full sell if not watched
def get_portfolio(ctx) -> dict      # GET /api/portfolio shape

async def add_ticker(ctx, ticker: str) -> list[dict]     # validates ^[A-Z.]{1,6}$, raises ValueError
async def remove_ticker(ctx, ticker: str) -> list[dict]
def list_watchlist(ctx) -> list[dict]                    # GET /api/watchlist shape
```

The LLM chat flow reuses these same functions for its actions.

### `app/llm/` (llm-engineer)

```python
async def handle_chat(ctx, message: str) -> dict   # POST /api/chat response shape
def create_chat_router(ctx) -> APIRouter           # POST /api/chat
```

### `app/main.py` (backend-engineer)

- Loads project-root `.env` with python-dotenv
- Lifespan: `init_db`, start market source with watchlist ∪ held tickers, start 30s snapshot task
- Registers routers (`/api/health`, portfolio, watchlist, stream, chat), then mounts
  `StaticFiles(directory=STATIC_DIR, html=True)` at `/` last, only if the directory exists.
  `STATIC_DIR` = env `STATIC_DIR`, else `backend/static`
- Run locally: `cd backend && uv run uvicorn app.main:app --port 8001`

## Frontend

- Next.js + TypeScript + Tailwind + Recharts, `output: 'export'`, build output in `frontend/out`
- Same-origin calls to `/api/*`; in `next dev`, proxy `/api/*` to `http://localhost:8002`
- Stable `data-testid` attributes for E2E (see below)

## E2E selectors (frontend-engineer provides, integration-tester uses)

`watchlist`, `watchlist-row-<TICKER>`, `price-<TICKER>`, `add-ticker-input`, `add-ticker-button`,
`remove-ticker-<TICKER>`, `cash-balance`, `total-value`, `connection-status` (with
`data-status="connected|reconnecting|disconnected"`), `trade-ticker`, `trade-quantity`,
`buy-button`, `sell-button`, `positions-table`, `position-row-<TICKER>`, `heatmap`,
`pnl-chart`, `main-chart`, `chat-input`, `chat-send`, `chat-message`, `chat-loading`,
`chat-action`.

## Docker

- Image `finally`, container `finally`, volume `finally-data:/app/db`, port 8000
- In the image: backend at `/app`, frontend export at `/app/static`, `ENV DB_PATH=/app/db/finally.db`,
  `ENV STATIC_DIR=/app/static`
- CMD: `uv run --no-sync uvicorn app.main:app --host 0.0.0.0 --port 8000` (or equivalent)
