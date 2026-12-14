import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import Heatmap from "@/components/Heatmap";
import PositionsTable from "@/components/PositionsTable";
import type { Position } from "@/lib/types";

const position: Position = {
  ticker: "AAPL", quantity: 10, avg_cost: 190, current_price: 195,
  market_value: 1950, unrealized_pnl: 50, pnl_percent: 2.63,
};

describe("PositionsTable", () => {
  it("renders a row per position", () => {
    render(<PositionsTable positions={[position]} />);
    const row = screen.getByTestId("position-row-AAPL");
    expect(row).toHaveTextContent("190.00");
    expect(row).toHaveTextContent("+$50.00");
    expect(row).toHaveTextContent("+2.63%");
  });
});

describe("Heatmap", () => {
  it("shows empty state without positions", () => {
    render(<Heatmap positions={[]} />);
    expect(screen.getByTestId("heatmap")).toHaveTextContent("No positions");
  });
});
