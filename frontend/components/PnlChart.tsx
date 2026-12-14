"use client";

import { CartesianGrid, Line, LineChart, Tooltip, XAxis, YAxis } from "recharts";
import { fmtMoney } from "@/lib/format";
import type { Snapshot } from "@/lib/types";
import Panel from "./Panel";

const fmtTime = (iso: string) => new Date(iso).toLocaleTimeString([], { hour12: false, hour: "2-digit", minute: "2-digit" });

/** Total portfolio value over time from portfolio_snapshots. */
export default function PnlChart({ snapshots }: { snapshots: Snapshot[] }) {
  const up = snapshots.length < 2 || snapshots.at(-1)!.total_value >= snapshots[0].total_value;
  return (
    <Panel title="Portfolio Value" className="h-full">
      <div data-testid="pnl-chart" data-points={snapshots.length} className="h-full w-full p-1">
        {snapshots.length === 0 ? (
          <p className="flex h-full items-center justify-center text-xs text-muted">No history yet</p>
        ) : (
          <LineChart responsive data={snapshots} style={{ width: "100%", height: "100%" }}>
            <CartesianGrid stroke="var(--color-line)" strokeDasharray="2 4" vertical={false} />
            <XAxis dataKey="recorded_at" tickFormatter={fmtTime} stroke="var(--color-muted)" fontSize={10} minTickGap={40} />
            <YAxis
              domain={["auto", "auto"]}
              orientation="right"
              stroke="var(--color-muted)"
              fontSize={10}
              width={64}
              tickFormatter={(v: number) => v.toFixed(0)}
            />
            <Tooltip
              contentStyle={{ background: "#121822", border: "1px solid #263041", fontSize: 12 }}
              labelFormatter={(l) => new Date(String(l)).toLocaleString()}
              formatter={(v) => [fmtMoney(Number(v)), "Value"]}
            />
            <Line
              dataKey="total_value"
              stroke={up ? "var(--color-primary)" : "var(--color-down)"}
              strokeWidth={1.5}
              dot={snapshots.length < 3}
              isAnimationActive={false}
            />
          </LineChart>
        )}
      </div>
    </Panel>
  );
}
