"use client";

import { useState, type FormEvent } from "react";
import type { PriceHistory } from "@/hooks/usePriceStream";
import { changeSinceFirst } from "@/lib/portfolio";
import type { PriceMap, WatchlistEntry } from "@/lib/types";
import Panel from "./Panel";
import WatchlistRow from "./WatchlistRow";

interface WatchlistProps {
  entries: WatchlistEntry[];
  prices: PriceMap;
  history: PriceHistory;
  selected: string | null;
  error: string | null;
  onSelect: (ticker: string) => void;
  onAdd: (ticker: string) => void;
  onRemove: (ticker: string) => void;
}

/** Watched tickers with live prices plus an add-ticker form. */
export default function Watchlist(props: WatchlistProps) {
  const { entries, prices, history, selected, error, onSelect, onAdd, onRemove } = props;
  const [input, setInput] = useState("");

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const ticker = input.trim().toUpperCase();
    if (!ticker) return;
    onAdd(ticker);
    setInput("");
  };

  return (
    <Panel title="Watchlist" right={<span className="text-[10px] text-muted">{entries.length}</span>} className="h-full">
      <div className="flex h-full flex-col">
        <div className="min-h-0 flex-1 overflow-y-auto">
          <table data-testid="watchlist" className="w-full text-sm">
            <thead className="sticky top-0 bg-panel text-[10px] uppercase tracking-widest text-muted">
              <tr>
                <th className="px-2 py-1 text-left font-normal">Sym</th>
                <th className="px-2 py-1 text-right font-normal">Last</th>
                <th className="px-2 py-1 text-right font-normal">Chg</th>
                <th className="px-1 py-1 text-left font-normal">Trend</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {entries.map(({ ticker, price }) => (
                <WatchlistRow
                  key={ticker}
                  ticker={ticker}
                  price={prices[ticker]?.price ?? price}
                  changePct={changeSinceFirst(history[ticker])}
                  history={history[ticker] ?? []}
                  selected={ticker === selected}
                  onSelect={onSelect}
                  onRemove={onRemove}
                />
              ))}
            </tbody>
          </table>
        </div>
        <form onSubmit={submit} className="flex shrink-0 gap-1 border-t border-line p-2">
          <input
            data-testid="add-ticker-input"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Add ticker"
            className="tabular min-w-0 flex-1 border border-line bg-bg px-2 py-1 text-sm uppercase outline-none focus:border-primary"
          />
          <button
            type="submit"
            data-testid="add-ticker-button"
            className="border border-primary px-3 text-xs font-semibold uppercase text-primary hover:bg-primary hover:text-bg"
          >
            Add
          </button>
        </form>
        {error && <p className="shrink-0 px-2 pb-2 text-xs text-down">{error}</p>}
      </div>
    </Panel>
  );
}
