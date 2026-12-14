import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import TradeBar from "@/components/TradeBar";

describe("TradeBar", () => {
  it("submits a trade and shows the backend error detail", async () => {
    const onTrade = vi.fn().mockRejectedValue(new Error("Insufficient cash"));
    render(<TradeBar ticker="aapl" onTickerChange={vi.fn()} onTrade={onTrade} />);

    await userEvent.type(screen.getByTestId("trade-quantity"), "5");
    await userEvent.click(screen.getByTestId("buy-button"));

    expect(onTrade).toHaveBeenCalledWith("AAPL", 5, "buy");
    expect(await screen.findByTestId("trade-error")).toHaveTextContent("Insufficient cash");
  });
});
