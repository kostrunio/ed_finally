"""Chat flow: build prompt, call the LLM, execute actions, store messages."""

import logging

from app import db, portfolio, watchlist
from app.context import AppContext
from app.llm.client import call_llm, is_mock, mock_response
from app.llm.prompt import build_messages
from app.llm.schema import ChatResponse, TradeRequest, WatchlistChange

logger = logging.getLogger(__name__)

FALLBACK_MESSAGE = "Sorry, I couldn't process that. Please try again."


async def handle_chat(ctx: AppContext, message: str) -> dict:
    """Handle one user chat message and return the POST /api/chat response."""
    response = await get_llm_response(ctx, message)
    watchlist_results = [await apply_watchlist_change(ctx, c) for c in response.watchlist_changes]
    trade_results = [apply_trade(ctx, t) for t in response.trades]
    text = response.message + failure_notes(trade_results, watchlist_results)
    actions = {"trades": trade_results, "watchlist_changes": watchlist_results}
    store_exchange(ctx, message, text, actions)
    return {"message": text, **actions}


async def get_llm_response(ctx: AppContext, message: str) -> ChatResponse:
    """Get the structured response from the mock or the real LLM; fall back on any failure."""
    if is_mock():
        return mock_response(message, [w["ticker"] for w in watchlist.list_watchlist(ctx)])
    try:
        return await call_llm(load_messages(ctx, message))
    except Exception:
        logger.exception("LLM call failed")
        return ChatResponse(message=FALLBACK_MESSAGE)


def load_messages(ctx: AppContext, message: str) -> list[dict]:
    """Load portfolio context and recent history, and build the LLM messages."""
    conn = db.connect(ctx.db_path)
    try:
        history = db.get_recent_chat_messages(conn, limit=10)
    finally:
        conn.close()
    return build_messages(portfolio.get_portfolio(ctx), watchlist.list_watchlist(ctx), history, message)


async def apply_watchlist_change(ctx: AppContext, change: WatchlistChange) -> dict:
    """Apply one watchlist change and report its status."""
    result = {"ticker": change.ticker.strip().upper(), "action": change.action}
    try:
        if change.action == "add":
            await watchlist.add_ticker(ctx, change.ticker)
        else:
            await watchlist.remove_ticker(ctx, change.ticker)
    except ValueError as e:
        return {**result, "status": "failed", "error": str(e)}
    return {**result, "status": "executed"}


def apply_trade(ctx: AppContext, trade: TradeRequest) -> dict:
    """Execute one trade and report its status."""
    try:
        filled = portfolio.execute_trade(ctx, trade.ticker, trade.side, trade.quantity)
    except portfolio.TradeError as e:
        return {
            "ticker": trade.ticker.strip().upper(),
            "side": trade.side,
            "quantity": trade.quantity,
            "status": "failed",
            "error": str(e),
        }
    return {**filled, "status": "executed"}


def failure_notes(trades: list[dict], changes: list[dict]) -> str:
    """Build a short note for each failed action, appended to the assistant message."""
    notes = [
        f"Could not {c['action']} {c['ticker']} on the watchlist: {c['error']}"
        for c in changes
        if c["status"] == "failed"
    ]
    notes += [
        f"Could not {t['side']} {t['quantity']:g} {t['ticker']}: {t['error']}"
        for t in trades
        if t["status"] == "failed"
    ]
    return "".join(f"\n\n{n}" for n in notes)


def store_exchange(ctx: AppContext, user_message: str, assistant_message: str, actions: dict) -> None:
    """Store the user message and the assistant message with its action results."""
    conn = db.connect(ctx.db_path)
    try:
        db.insert_chat_message(conn, "user", user_message)
        db.insert_chat_message(conn, "assistant", assistant_message, actions)
    finally:
        conn.close()
