"use client";

import { useFlash } from "@/hooks/useFlash";
import { fmtPct, fmtPrice, signColor } from "@/lib/format";
import type { PricePoint } from "@/lib/types";
import Sparkline from "./Sparkline";

interface WatchlistRowProps {
  ticker: string;
  price: number | null;
  changePct: number | null;
  history: PricePoint[];
  selected: boolean;
  onSelect: (ticker: string) => void;
  onRemove: (ticker: string) => void;
}

/** One watchlist line: ticker, flashing price, change since first tick, sparkline. */
export default function WatchlistRow(props: WatchlistRowProps) {
  const { ticker, price, changePct, history, selected, onSelect, onRemove } = props;
  const flashRef = useFlash<HTMLTableRowElement>(price);
  return (
    <tr
      ref={flashRef}
      data-testid={`watchlist-row-${ticker}`}
      onClick={() => onSelect(ticker)}
      className={`flash-target group cursor-pointer border-b border-line/60 hover:bg-panel-2 ${
        selected ? "bg-panel-2 shadow-[inset_2px_0_0_var(--color-primary)]" : ""
      }`}
    >
      <td className="px-2 py-1 font-semibold">{ticker}</td>
      <td data-testid={`price-${ticker}`} className="tabular px-2 py-1 text-right">
        {fmtPrice(price)}
      </td>
      <td className={`tabular px-2 py-1 text-right text-xs ${signColor(changePct ?? 0)}`}>
        {changePct == null ? "--" : fmtPct(changePct)}
      </td>
      <td className="px-1 py-0.5">
        <Sparkline data={history} />
      </td>
      <td className="w-6 pr-2 text-right">
        <button
          type="button"
          data-testid={`remove-ticker-${ticker}`}
          aria-label={`Remove ${ticker}`}
          onClick={(e) => {
            e.stopPropagation();
            onRemove(ticker);
          }}
          className="text-muted opacity-40 hover:text-down group-hover:opacity-100"
        >
          x
        </button>
      </td>
    </tr>
  );
}
