"""Tests for the SSE streaming endpoint."""

import json
from unittest.mock import MagicMock

from app.market.cache import PriceCache
from app.market.stream import _generate_events, create_stream_router


class FakeRequest:
    """Request stub that reports a disconnect after `connected_checks` checks."""

    def __init__(self, connected_checks: int = 1) -> None:
        self._remaining = connected_checks
        self.client = MagicMock(host="127.0.0.1")

    async def is_disconnected(self) -> bool:
        if self._remaining <= 0:
            return True
        self._remaining -= 1
        return False


async def _collect(cache, request, interval=0.001):
    return [chunk async for chunk in _generate_events(cache, request, interval=interval)]


async def test_first_event_is_retry():
    events = await _collect(PriceCache(), FakeRequest(0))
    assert events == ["retry: 1000\n\n"]


async def test_data_event_shape():
    cache = PriceCache()
    cache.update("AAPL", 190.0)
    cache.update("AAPL", 190.5)
    events = await _collect(cache, FakeRequest(1))
    assert events[0] == "retry: 1000\n\n"
    assert events[1].startswith("data: ") and events[1].endswith("\n\n")
    payload = json.loads(events[1][len("data: "):])
    assert payload["AAPL"]["price"] == 190.5
    assert payload["AAPL"]["direction"] == "up"


async def test_no_event_when_version_unchanged():
    cache = PriceCache()
    cache.update("AAPL", 190.0)
    events = await _collect(cache, FakeRequest(3))
    assert sum(e.startswith("data:") for e in events) == 1


async def test_removal_emits_empty_event():
    cache = PriceCache()
    cache.update("AAPL", 190.0)

    class Req(FakeRequest):
        async def is_disconnected(self):
            if self._remaining == 1:
                cache.remove("AAPL")
            return await super().is_disconnected()

    events = await _collect(cache, Req(2))
    data = [e for e in events if e.startswith("data:")]
    assert json.loads(data[-1][len("data: "):]) == {}


async def test_cancelled_error_propagates():
    import asyncio

    import pytest

    gen = _generate_events(PriceCache(), FakeRequest(100), interval=10)
    await gen.__anext__()  # retry
    await gen.__anext__()  # initial (empty) data event
    task = asyncio.create_task(gen.__anext__())
    await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


def test_router_is_per_call():
    a = create_stream_router(PriceCache())
    b = create_stream_router(PriceCache())
    assert a is not b
    assert len(a.routes) == 1 and len(b.routes) == 1
