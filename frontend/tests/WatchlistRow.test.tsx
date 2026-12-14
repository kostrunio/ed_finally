import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import WatchlistRow from "@/components/WatchlistRow";

const renderRow = (price: number | null) => (
  <table>
    <tbody>
      <WatchlistRow
        ticker="AAPL"
        price={price}
        changePct={1.5}
        history={[]}
        selected={false}
        onSelect={vi.fn()}
        onRemove={vi.fn()}
      />
    </tbody>
  </table>
);

describe("WatchlistRow", () => {
  it("renders ticker, price and change", () => {
    render(renderRow(190.123));
    expect(screen.getByTestId("price-AAPL")).toHaveTextContent("190.12");
    expect(screen.getByText("+1.50%")).toBeInTheDocument();
  });

  it("flashes green on uptick and red on downtick, then clears", () => {
    vi.useFakeTimers();
    const { rerender } = render(renderRow(100));
    const row = screen.getByTestId("watchlist-row-AAPL");
    expect(row).not.toHaveClass("flash-up");

    rerender(renderRow(101));
    expect(row).toHaveClass("flash-up");

    rerender(renderRow(99));
    expect(row).toHaveClass("flash-down");
    expect(row).not.toHaveClass("flash-up");

    vi.advanceTimersByTime(600);
    expect(row).not.toHaveClass("flash-down");
    vi.useRealTimers();
  });
});
