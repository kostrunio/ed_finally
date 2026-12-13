"use client";

import { Area, AreaChart, CartesianGrid, Tooltip, XAxis, YAxis } from "recharts";
import { fmtPct, fmtPrice, signColor } from "@/lib/format";
import { changeSinceFirst } from "@/lib/portfolio";
import type { PricePoint } from "@/lib/types";
import Panel from "./Panel";

const fmtTime = (t: number) => new Date(t * 1000).toLocaleTimeString([], { hour12: false });

interface MainChartProps {
  ticker: string | null;
  history: PricePoint[];
}

/** Large price chart for the selected ticker, built from ticks since page load. */
export default function MainChart({ ticker, history }: MainChartProps) {
  const last = history.at(-1)?.price ?? null;
  const change = changeSinceFirst(history);
  const color = (change ?? 0) >= 0 ? "var(--color-up)" : "var(--color-down)";

  const summary = ticker && (
    <span className="tabular text-xs">
      <span className="mr-2 text-text">{ticker}</span>
      <span className="mr-2">{fmtPrice(last)}</span>
      {change != null && <span className={signColor(change)}>{fmtPct(change)}</span>}
    </span>
  );

  return (
    <Panel title="Chart" right={summary} className="h-full">
      <div data-testid="main-chart" className="h-full w-full p-1">
        {history.length < 2 ? (
          <p className="flex h-full items-center justify-center text-xs text-muted">
            {ticker ? `Waiting for ${ticker} ticks...` : "Select a ticker"}
          </p>
        ) : (
          <AreaChart responsive data={history} style={{ width: "100%", height: "100%" }}>
            <defs>
              <linearGradient id="mainFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={color} stopOpacity={0.35} />
                <stop offset="100%" stopColor={color} stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid stroke="var(--color-line)" strokeDasharray="2 4" vertical={false} />
            <XAxis
              dataKey="time"
              tickFormatter={fmtTime}
              stroke="var(--color-muted)"
              fontSize={10}
              minTickGap={60}
            />
            <YAxis
              domain={["auto", "auto"]}
              orientation="right"
              stroke="var(--color-muted)"
              fontSize={10}
              width={56}
              tickFormatter={(v: number) => v.toFixed(2)}
            />
            <Tooltip
              contentStyle={{ background: "#121822", border: "1px solid #263041", fontSize: 12 }}
              labelFormatter={(t) => fmtTime(Number(t))}
              formatter={(v) => [Number(v).toFixed(2), "Price"]}
            />
            <Area
              dataKey="price"
              type="linear"
              stroke={color}
              strokeWidth={1.5}
              fill="url(#mainFill)"
              isAnimationActive={false}
            />
          </AreaChart>
        )}
      </div>
    </Panel>
  );
}
