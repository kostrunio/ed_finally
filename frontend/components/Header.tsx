import type { ConnectionStatus } from "@/lib/types";
import { fmtMoney } from "@/lib/format";

const STATUS_COLOR: Record<ConnectionStatus, string> = {
  connected: "bg-up",
  reconnecting: "bg-accent",
  disconnected: "bg-down",
};

interface HeaderProps {
  totalValue: number | null;
  cash: number | null;
  status: ConnectionStatus;
}

function Stat({ label, value, testId }: { label: string; value: number | null; testId: string }) {
  return (
    <div className="flex flex-col items-end leading-tight">
      <span className="text-[10px] uppercase tracking-widest text-muted">{label}</span>
      <span data-testid={testId} className="tabular text-base text-text">
        {value == null ? "--" : fmtMoney(value)}
      </span>
    </div>
  );
}

/** Top bar: brand, live portfolio value, cash and stream connection status. */
export default function Header({ totalValue, cash, status }: HeaderProps) {
  return (
    <header className="flex h-12 shrink-0 items-center justify-between border-b border-line bg-panel px-4">
      <div className="flex items-baseline gap-3">
        <span className="text-lg font-bold tracking-tight text-accent">FinAlly</span>
        <span className="text-[11px] uppercase tracking-[0.2em] text-muted">AI Trading Workstation</span>
      </div>
      <div className="flex items-center gap-8">
        <Stat label="Portfolio" value={totalValue} testId="total-value" />
        <Stat label="Cash" value={cash} testId="cash-balance" />
        <div
          data-testid="connection-status"
          data-status={status}
          title={status}
          className="flex items-center gap-2 text-[11px] uppercase tracking-widest text-muted"
        >
          <span className={`h-2.5 w-2.5 rounded-full ${STATUS_COLOR[status]}`} />
          {status}
        </div>
      </div>
    </header>
  );
}
