"""LLM calls via LiteLLM -> OpenRouter (Cerebras), plus the deterministic mock."""

import os

from litellm import acompletion

from app.llm.schema import ChatResponse, TradeRequest

MODEL = "openrouter/openai/gpt-oss-120b"
EXTRA_BODY = {"provider": {"order": ["cerebras"]}}


def is_mock() -> bool:
    """True when LLM_MOCK=true."""
    return os.getenv("LLM_MOCK", "").lower() == "true"


async def call_llm(messages: list[dict]) -> ChatResponse:
    """Call the real LLM with structured output and parse the response."""
    response = await acompletion(
        model=MODEL,
        messages=messages,
        response_format=ChatResponse,
        reasoning_effort="low",
        extra_body=EXTRA_BODY,
    )
    return ChatResponse.model_validate_json(response.choices[0].message.content)


def mock_response(message: str, watchlist: list[str]) -> ChatResponse:
    """Deterministic mock: buy 1 share of the first watchlist ticker if asked to buy."""
    if "buy" in message.lower() and watchlist:
        ticker = watchlist[0]
        return ChatResponse(
            message=f"Mock: buying 1 share of {ticker}.",
            trades=[TradeRequest(ticker=ticker, side="buy", quantity=1)],
        )
    return ChatResponse(message=f"Mock response: {message}")
