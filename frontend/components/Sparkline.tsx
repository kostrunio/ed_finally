import { Line, LineChart, YAxis } from "recharts";
import type { PricePoint } from "@/lib/types";

const POINTS = 80;

/** Tiny price line; green when the series is up since its first point, red otherwise. */
export default function Sparkline({ data }: { data: PricePoint[] }) {
  const points = data.slice(-POINTS);
  if (points.length < 2) return <div className="h-6 w-20" />;
  const up = points[points.length - 1].price >= points[0].price;
  return (
    <LineChart width={80} height={24} data={points}>
      <YAxis hide domain={["dataMin", "dataMax"]} />
      <Line
        dataKey="price"
        stroke={up ? "var(--color-up)" : "var(--color-down)"}
        strokeWidth={1.25}
        dot={false}
        isAnimationActive={false}
      />
    </LineChart>
  );
}
