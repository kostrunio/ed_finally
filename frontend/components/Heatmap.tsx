"use client";

import { Treemap, type TreemapNode } from "recharts";
import { fmtPct, fmtPrice } from "@/lib/format";
import { heatColor } from "@/lib/portfolio";
import type { Position } from "@/lib/types";
import Panel from "./Panel";

function Tile(node: TreemapNode) {
  const { x, y, width, height, name, depth } = node;
  if (depth !== 1) return <g />;
  const pnl = Number(node.pnl_percent);
  return (
    <g data-testid={`heatmap-tile-${name}`} data-pnl={pnl >= 0 ? "up" : "down"}>
      <rect x={x} y={y} width={width} height={height} fill={heatColor(pnl)} stroke="#0d1117" strokeWidth={2} />
      {width > 44 && height > 28 && (
        <>
          <text x={x + 6} y={y + 16} fill="#e6edf3" fontSize={12} fontWeight={600}>
            {name}
          </text>
          <text x={x + 6} y={y + 30} fill="#e6edf3" fontSize={10} fontFamily="ui-monospace, monospace">
            {fmtPct(pnl)}
          </text>
        </>
      )}
    </g>
  );
}

/** Treemap of positions sized by market value and colored by unrealized P&L. */
export default function Heatmap({ positions }: { positions: Position[] }) {
  const data = positions.map((p) => ({
    name: p.ticker,
    value: p.market_value,
    pnl_percent: p.pnl_percent,
    price: fmtPrice(p.current_price),
  }));
  return (
    <Panel title="Heatmap" className="h-full">
      <div data-testid="heatmap" className="h-full w-full p-1">
        {data.length === 0 ? (
          <p className="flex h-full items-center justify-center text-xs text-muted">No positions</p>
        ) : (
          <Treemap
            data={data}
            dataKey="value"
            nameKey="name"
            width="100%"
            height="100%"
            content={Tile}
            isAnimationActive={false}
          />
        )}
      </div>
    </Panel>
  );
}
