"use client";

import { useState } from "react";

interface TradeBarProps {
  ticker: string;
  onTickerChange: (ticker: string) => void;
  onTrade: (ticker: string, quantity: number, side: "buy" | "sell") => Promise<void>;
}

/** Market-order entry: ticker, quantity, buy and sell. Shows the backend error detail on failure. */
export default function TradeBar({ ticker, onTickerChange, onTrade }: TradeBarProps) {
  const [quantity, setQuantity] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (side: "buy" | "sell") => {
    setBusy(true);
    setError(null);
    try {
      await onTrade(ticker.trim().toUpperCase(), Number(quantity), side);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const input = "tabular border border-line bg-bg px-2 py-1 text-sm outline-none focus:border-primary";
  return (
    <div className="flex shrink-0 items-center gap-2 border border-line bg-panel px-2 py-1.5">
      <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-accent">Trade</span>
      <input
        data-testid="trade-ticker"
        aria-label="Ticker"
        value={ticker}
        onChange={(e) => onTickerChange(e.target.value)}
        placeholder="TICKER"
        className={`${input} w-24 uppercase`}
      />
      <input
        data-testid="trade-quantity"
        aria-label="Quantity"
        type="number"
        min="0"
        step="any"
        value={quantity}
        onChange={(e) => setQuantity(e.target.value)}
        placeholder="Qty"
        className={`${input} w-24`}
      />
      <button
        type="button"
        data-testid="buy-button"
        disabled={busy}
        onClick={() => submit("buy")}
        className="bg-up/90 px-4 py-1 text-xs font-bold uppercase text-bg hover:bg-up disabled:opacity-50"
      >
        Buy
      </button>
      <button
        type="button"
        data-testid="sell-button"
        disabled={busy}
        onClick={() => submit("sell")}
        className="bg-down/90 px-4 py-1 text-xs font-bold uppercase text-bg hover:bg-down disabled:opacity-50"
      >
        Sell
      </button>
      {error && (
        <span data-testid="trade-error" className="truncate text-xs text-down">
          {error}
        </span>
      )}
    </div>
  );
}
