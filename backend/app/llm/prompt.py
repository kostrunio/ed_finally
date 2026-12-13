"""Prompt construction for the chat LLM."""

import json

SYSTEM_PROMPT = """You are FinAlly, an AI trading assistant inside a simulated trading workstation.
The user trades a virtual portfolio with fake money. Market orders only, instant fill at the current price.

You can:
- Analyze portfolio composition, risk concentration, and P&L
- Suggest trades with reasoning
- Execute trades when the user asks or agrees, by listing them in "trades"
- Manage the watchlist proactively, by listing changes in "watchlist_changes"

Rules:
- Be concise and data-driven. Use the numbers from the portfolio context.
- A ticker must be on the watchlist or held before it can be traded. To buy a new ticker, add it to the watchlist in the same response.
- Only include trades the user asked for or agreed to.
- Tickers are uppercase symbols such as AAPL.
- Always respond with valid JSON matching the schema: {"message": str, "trades": [{"ticker", "side": "buy"|"sell", "quantity"}], "watchlist_changes": [{"ticker", "action": "add"|"remove"}]}.
"""


def build_context(portfolio: dict, watchlist: list[dict]) -> str:
    """Render the user's portfolio and watchlist as a context message."""
    return "Current portfolio:\n" + json.dumps(
        {"portfolio": portfolio, "watchlist": watchlist}, indent=1
    )


def build_messages(portfolio: dict, watchlist: list[dict], history: list[dict], message: str) -> list[dict]:
    """Build the full LLM message list: system, context, history, new user message."""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "system", "content": build_context(portfolio, watchlist)},
    ]
    messages += [{"role": m["role"], "content": m["content"]} for m in history]
    messages.append({"role": "user", "content": message})
    return messages
