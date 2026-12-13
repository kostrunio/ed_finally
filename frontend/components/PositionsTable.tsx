import { fmtPct, fmtPrice, fmtQty, fmtSigned, signColor } from "@/lib/format";
import type { Position } from "@/lib/types";
import Panel from "./Panel";

const HEADERS = ["Sym", "Qty", "Avg Cost", "Last", "Unrl P&L", "%"];

/** Holdings table re-valued with live prices. */
export default function PositionsTable({ positions }: { positions: Position[] }) {
  return (
    <Panel title="Positions" className="h-full">
      <div className="h-full overflow-y-auto">
        <table data-testid="positions-table" className="w-full text-sm">
          <thead className="sticky top-0 bg-panel text-[10px] uppercase tracking-widest text-muted">
            <tr>
              {HEADERS.map((h, i) => (
                <th key={h} className={`px-2 py-1 font-normal ${i === 0 ? "text-left" : "text-right"}`}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="tabular">
            {positions.map((p) => (
              <tr key={p.ticker} data-testid={`position-row-${p.ticker}`} className="border-b border-line/60">
                <td className="px-2 py-1 font-sans font-semibold">{p.ticker}</td>
                <td className="px-2 py-1 text-right">{fmtQty(p.quantity)}</td>
                <td className="px-2 py-1 text-right">{fmtPrice(p.avg_cost)}</td>
                <td className="px-2 py-1 text-right">{fmtPrice(p.current_price)}</td>
                <td className={`px-2 py-1 text-right ${signColor(p.unrealized_pnl)}`}>{fmtSigned(p.unrealized_pnl)}</td>
                <td className={`px-2 py-1 text-right ${signColor(p.pnl_percent)}`}>{fmtPct(p.pnl_percent)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {positions.length === 0 && <p className="p-3 text-center text-xs text-muted">No positions</p>}
      </div>
    </Panel>
  );
}
