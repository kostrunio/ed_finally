"""Watchlist endpoints."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.context import AppContext
from app.watchlist import add_ticker, list_watchlist, remove_ticker


class AddTickerRequest(BaseModel):
    """Body for POST /api/watchlist."""

    ticker: str


def create_watchlist_router(ctx: AppContext) -> APIRouter:
    """Build the /api/watchlist router bound to the app context."""
    router = APIRouter(prefix="/api/watchlist", tags=["watchlist"])

    @router.get("")
    async def get_watchlist() -> list[dict]:
        return list_watchlist(ctx)

    @router.post("")
    async def add(req: AddTickerRequest) -> list[dict]:
        try:
            return await add_ticker(ctx, req.ticker)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

    @router.delete("/{ticker}")
    async def remove(ticker: str) -> list[dict]:
        return await remove_ticker(ctx, ticker)

    return router
