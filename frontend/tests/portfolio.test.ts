import { describe, expect, it } from "vitest";
import { changeSinceFirst, heatColor, livePositions, liveTotalValue } from "@/lib/portfolio";
import { appendHistory } from "@/hooks/usePriceStream";
import type { Portfolio, PriceUpdate } from "@/lib/types";

const tick = (ticker: string, price: number, timestamp = 1): PriceUpdate => ({
  ticker, price, previous_price: price, timestamp, change: 0, change_percent: 0, direction: "flat",
});

const portfolio: Portfolio = {
  cash_balance: 8000,
  total_value: 10000,
  positions: [
    { ticker: "AAPL", quantity: 10, avg_cost: 190, current_price: 190, market_value: 1900, unrealized_pnl: 0, pnl_percent: 0 },
  ],
};

describe("portfolio math", () => {
  it("revalues positions with live prices", () => {
    const [p] = livePositions(portfolio.positions, { AAPL: tick("AAPL", 200) });
    expect(p.market_value).toBe(2000);
    expect(p.unrealized_pnl).toBe(100);
    expect(p.pnl_percent).toBeCloseTo(5.263, 3);
  });

  it("falls back to API price when no tick yet", () => {
    expect(livePositions(portfolio.positions, {})[0].current_price).toBe(190);
  });

  it("computes live total as cash plus market value", () => {
    expect(liveTotalValue(portfolio, { AAPL: tick("AAPL", 195) })).toBe(9950);
  });

  it("computes change since first price", () => {
    expect(changeSinceFirst([{ time: 1, price: 100 }, { time: 2, price: 102 }])).toBeCloseTo(2);
    expect(changeSinceFirst([])).toBeNull();
  });

  it("colors heatmap by P&L sign", () => {
    expect(heatColor(3)).toMatch(/^rgba\(47, 191, 113/);
    expect(heatColor(-3)).toMatch(/^rgba\(239, 83, 80/);
  });

  it("appends only new ticks to history", () => {
    let h = appendHistory({}, { AAPL: tick("AAPL", 100, 1) });
    h = appendHistory(h, { AAPL: tick("AAPL", 100, 1) });
    h = appendHistory(h, { AAPL: tick("AAPL", 101, 2) });
    expect(h.AAPL.map((p) => p.price)).toEqual([100, 101]);
  });
});
