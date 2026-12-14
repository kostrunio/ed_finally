"""FastAPI application entry point."""

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app import db
from app.context import AppContext
from app.llm import create_chat_router
from app.market import PriceCache, create_market_data_source, create_stream_router
from app.routes.health import router as health_router
from app.routes.portfolio import create_portfolio_router
from app.routes.watchlist import create_watchlist_router
from app.snapshots import run_snapshots
from app.watchlist import tracked_tickers

BACKEND_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BACKEND_DIR.parent / ".env")


def create_app(db_path: str | None = None, static_dir: str | None = None) -> FastAPI:
    """Build the FastAPI app with its context, routers and static frontend."""
    cache = PriceCache()
    ctx = AppContext(
        db_path=db_path or db.get_db_path(),
        cache=cache,
        source=create_market_data_source(cache),
    )
    app = FastAPI(title="FinAlly", lifespan=_lifespan(ctx))
    app.state.ctx = ctx
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.include_router(health_router)
    app.include_router(create_portfolio_router(ctx))
    app.include_router(create_watchlist_router(ctx))
    app.include_router(create_stream_router(cache))
    app.include_router(create_chat_router(ctx))
    static_dir = static_dir or os.environ.get("STATIC_DIR") or str(BACKEND_DIR / "static")
    if Path(static_dir).is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
    return app


def _lifespan(ctx: AppContext):
    """Init the DB, start market data and the snapshot task; stop them on shutdown."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.init_db(ctx.db_path)
        conn = db.connect(ctx.db_path)
        try:
            tickers = tracked_tickers(conn)
        finally:
            conn.close()
        await ctx.source.start(tickers)
        snapshot_task = asyncio.create_task(run_snapshots(ctx))
        yield
        snapshot_task.cancel()
        await ctx.source.stop()

    return lifespan


async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Return request validation errors as HTTP 400 with a string detail."""
    first = exc.errors()[0]
    field = ".".join(str(p) for p in first["loc"] if p != "body")
    return JSONResponse(status_code=400, content={"detail": f"{field}: {first['msg']}"})


app = create_app()
