"use client";

import { useEffect, useState } from "react";
import type { ConnectionStatus, PriceMap, PricePoint } from "@/lib/types";

const MAX_POINTS = 600;

export type PriceHistory = Record<string, PricePoint[]>;

/** Append any new ticks from an SSE event to the per-ticker history. */
export function appendHistory(history: PriceHistory, update: PriceMap): PriceHistory {
  const next = { ...history };
  for (const { ticker, price, timestamp } of Object.values(update)) {
    const points = next[ticker] ?? [];
    if (points.at(-1)?.time === timestamp) continue;
    next[ticker] = [...points, { time: timestamp, price }].slice(-MAX_POINTS);
  }
  return next;
}

/** Subscribe to /api/stream/prices and accumulate prices and history since page load. */
export function usePriceStream() {
  const [prices, setPrices] = useState<PriceMap>({});
  const [history, setHistory] = useState<PriceHistory>({});
  const [status, setStatus] = useState<ConnectionStatus>("reconnecting");

  useEffect(() => {
    const source = new EventSource("/api/stream/prices");
    source.onopen = () => setStatus("connected");
    source.onerror = () =>
      setStatus(source.readyState === EventSource.CLOSED ? "disconnected" : "reconnecting");
    source.onmessage = (event) => {
      const update = JSON.parse(event.data) as PriceMap;
      setStatus("connected");
      setPrices((prev) => ({ ...prev, ...update }));
      setHistory((prev) => appendHistory(prev, update));
    };
    return () => source.close();
  }, []);

  return { prices, history, status };
}
