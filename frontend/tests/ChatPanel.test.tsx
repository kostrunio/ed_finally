import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import ChatPanel from "@/components/ChatPanel";
import type { ChatResponse } from "@/lib/types";

const response: ChatResponse = {
  message: "Bought 5 AAPL.",
  trades: [
    { ticker: "AAPL", side: "buy", quantity: 5, price: 190.12, status: "executed" },
    { ticker: "TSLA", side: "buy", quantity: 500, status: "failed", error: "Insufficient cash" },
  ],
  watchlist_changes: [{ ticker: "PYPL", action: "add", status: "executed" }],
};

afterEach(() => vi.unstubAllGlobals());

describe("ChatPanel", () => {
  it("shows loading, then the reply with inline actions", async () => {
    let resolve!: (r: Response) => void;
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((r) => (resolve = r))));
    const onResponse = vi.fn();
    render(<ChatPanel onResponse={onResponse} />);

    await userEvent.type(screen.getByTestId("chat-input"), "Buy 5 AAPL");
    await userEvent.click(screen.getByTestId("chat-send"));
    expect(screen.getByTestId("chat-loading")).toBeInTheDocument();

    resolve(new Response(JSON.stringify(response), { status: 200 }));
    await waitFor(() => expect(screen.queryByTestId("chat-loading")).not.toBeInTheDocument());

    const messages = screen.getAllByTestId("chat-message");
    expect(messages).toHaveLength(2);
    expect(messages[1]).toHaveTextContent("Bought 5 AAPL.");
    const actions = screen.getAllByTestId("chat-action");
    expect(actions.map((a) => a.textContent)).toEqual([
      "Added PYPL to watchlist",
      "Bought 5 AAPL @ 190.12",
      "BUY 500 TSLA failed: Insufficient cash",
    ]);
    expect(onResponse).toHaveBeenCalledWith(response);
  });
});
