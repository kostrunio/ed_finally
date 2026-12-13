"""Portfolio endpoints."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app import db
from app.context import AppContext
from app.portfolio import TradeError, execute_trade, get_portfolio


class TradeRequest(BaseModel):
    """Body for POST /api/portfolio/trade."""

    ticker: str
    quantity: float
    side: str


def create_portfolio_router(ctx: AppContext) -> APIRouter:
    """Build the /api/portfolio router bound to the app context."""
    router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])

    @router.get("")
    async def portfolio() -> dict:
        return get_portfolio(ctx)

    @router.post("/trade")
    async def trade(req: TradeRequest) -> dict:
        try:
            result = execute_trade(ctx, req.ticker, req.side, req.quantity)
        except TradeError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {**result, "portfolio": get_portfolio(ctx)}

    @router.get("/history")
    async def history() -> list[dict]:
        conn = db.connect(ctx.db_path)
        try:
            return db.get_snapshots(conn)
        finally:
            conn.close()

    return router
