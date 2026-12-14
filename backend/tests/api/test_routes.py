"""API route tests: status codes, response shapes and error format."""


def trade(client, ticker, side, quantity):
    return client.post(
        "/api/portfolio/trade", json={"ticker": ticker, "side": side, "quantity": quantity}
    )


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_initial_portfolio(client):
    body = client.get("/api/portfolio").json()
    assert body == {"cash_balance": 10000.0, "total_value": 10000.0, "positions": []}


def test_buy_returns_fill_and_portfolio(client):
    r = trade(client, "aapl", "buy", 10)
    assert r.status_code == 200
    body = r.json()
    assert {k: body[k] for k in ("ticker", "side", "quantity", "price")} == {
        "ticker": "AAPL", "side": "buy", "quantity": 10, "price": 100.0,
    }
    assert body["portfolio"]["cash_balance"] == 9000.0
    position = body["portfolio"]["positions"][0]
    assert set(position) == {
        "ticker", "quantity", "avg_cost", "current_price",
        "market_value", "unrealized_pnl", "pnl_percent",
    }


def test_insufficient_cash_is_400(client):
    r = trade(client, "AAPL", "buy", 1000)
    assert r.status_code == 400
    assert r.json() == {"detail": "Insufficient cash"}


def test_no_price_is_400(client):
    r = trade(client, "XYZ", "buy", 1)
    assert r.status_code == 400
    assert r.json() == {"detail": "No price for XYZ - add it to the watchlist first"}


def test_bad_side_and_quantity_are_400(client):
    assert trade(client, "AAPL", "hold", 1).status_code == 400
    assert trade(client, "AAPL", "buy", 0).status_code == 400
    r = trade(client, "AAPL", "buy", "abc")
    assert r.status_code == 400
    assert isinstance(r.json()["detail"], str)


def test_history_has_snapshot_after_trade(client):
    trade(client, "AAPL", "buy", 1)
    history = client.get("/api/portfolio/history").json()
    assert len(history) >= 1
    assert set(history[-1]) == {"total_value", "recorded_at"}


def test_watchlist_default(client):
    body = client.get("/api/watchlist").json()
    assert len(body) == 10
    assert body[0] == {"ticker": "AAPL", "price": 100.0, "previous_price": 100.0,
                       "direction": "flat"}


def test_watchlist_add_remove_idempotent(client):
    assert client.post("/api/watchlist", json={"ticker": "pypl"}).status_code == 200
    body = client.post("/api/watchlist", json={"ticker": "PYPL"}).json()
    assert [w["ticker"] for w in body].count("PYPL") == 1
    assert client.delete("/api/watchlist/PYPL").status_code == 200
    r = client.delete("/api/watchlist/PYPL")
    assert r.status_code == 200
    assert "PYPL" not in [w["ticker"] for w in r.json()]


def test_watchlist_invalid_ticker_is_400(client):
    r = client.post("/api/watchlist", json={"ticker": "BAD1"})
    assert r.status_code == 400
    assert "detail" in r.json()


def test_chat_mock_buys(client):
    r = client.post("/api/chat", json={"message": "please buy"})
    assert r.status_code == 200
    body = r.json()
    assert body["trades"][0]["status"] == "executed"
    assert client.get("/api/portfolio").json()["positions"][0]["ticker"] == "AAPL"
