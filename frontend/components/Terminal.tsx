"use client";

import { useCallback, useEffect, useState } from "react";
import { usePriceStream } from "@/hooks/usePriceStream";
import * as api from "@/lib/api";
import { livePositions, liveTotalValue } from "@/lib/portfolio";
import type { Portfolio, Snapshot, WatchlistEntry } from "@/lib/types";
import ChatPanel from "./ChatPanel";
import Header from "./Header";
import Heatmap from "./Heatmap";
import MainChart from "./MainChart";
import PnlChart from "./PnlChart";
import PositionsTable from "./PositionsTable";
import TradeBar from "./TradeBar";
import Watchlist from "./Watchlist";

const HISTORY_POLL_MS = 30_000;

/** The whole workstation: owns server state and wires panels together. */
export default function Terminal() {
  const { prices, history, status } = usePriceStream();
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null);
  const [watchlist, setWatchlist] = useState<WatchlistEntry[]>([]);
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [tradeTicker, setTradeTicker] = useState("");
  const [watchError, setWatchError] = useState<string | null>(null);

  const refreshPortfolio = useCallback(() => {
    api.getPortfolio().then(setPortfolio).catch(() => {});
    api.getHistory().then(setSnapshots).catch(() => {});
  }, []);

  const refreshWatchlist = useCallback(() => {
    api.getWatchlist().then(setWatchlist).catch(() => {});
  }, []);

  useEffect(() => {
    refreshPortfolio();
    refreshWatchlist();
    const timer = setInterval(() => api.getHistory().then(setSnapshots).catch(() => {}), HISTORY_POLL_MS);
    return () => clearInterval(timer);
  }, [refreshPortfolio, refreshWatchlist]);

  const updateWatchlist = (call: Promise<WatchlistEntry[]>) => {
    setWatchError(null);
    call.then(setWatchlist).catch((e: Error) => setWatchError(e.message));
  };

  const handleTrade = async (ticker: string, quantity: number, side: "buy" | "sell") => {
    const res = await api.executeTrade(ticker, quantity, side);
    setPortfolio(res.portfolio);
    api.getHistory().then(setSnapshots).catch(() => {});
  };

  const selectTicker = (ticker: string) => {
    setSelected(ticker);
    setTradeTicker(ticker);
  };

  const activeTicker = selected ?? watchlist[0]?.ticker ?? null;
  const positions = portfolio ? livePositions(portfolio.positions, prices) : [];

  return (
    <div className="flex h-full flex-col">
      <Header
        totalValue={portfolio ? liveTotalValue(portfolio, prices) : null}
        cash={portfolio?.cash_balance ?? null}
        status={status}
      />
      <div className="flex min-h-0 flex-1">
        <main className="grid min-h-0 min-w-0 flex-1 grid-cols-[minmax(300px,340px)_1fr] grid-rows-[minmax(0,1fr)] gap-1 p-1">
          <Watchlist
            entries={watchlist}
            prices={prices}
            history={history}
            selected={activeTicker}
            error={watchError}
            onSelect={selectTicker}
            onAdd={(t) => updateWatchlist(api.addTicker(t))}
            onRemove={(t) => updateWatchlist(api.removeTicker(t))}
          />
          <div className="grid min-h-0 min-w-0 grid-rows-[minmax(0,5fr)_minmax(0,4fr)_auto_minmax(0,3fr)] gap-1">
            <MainChart ticker={activeTicker} history={activeTicker ? history[activeTicker] ?? [] : []} />
            <div className="grid min-h-0 grid-cols-2 gap-1">
              <Heatmap positions={positions} />
              <PnlChart snapshots={snapshots} />
            </div>
            <TradeBar ticker={tradeTicker} onTickerChange={setTradeTicker} onTrade={handleTrade} />
            <PositionsTable positions={positions} />
          </div>
        </main>
        <ChatPanel
          onResponse={(res) => {
            refreshPortfolio();
            if (res.watchlist_changes?.length) refreshWatchlist();
          }}
        />
      </div>
    </div>
  );
}
