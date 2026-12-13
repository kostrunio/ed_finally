import { fmtPrice, fmtQty } from "@/lib/format";
import type { ChatMessage, TradeAction, WatchlistAction } from "@/lib/types";

function describeTrade(t: TradeAction) {
  const verb = t.side === "buy" ? "Bought" : "Sold";
  if (t.status === "executed") return `${verb} ${fmtQty(t.quantity)} ${t.ticker} @ ${fmtPrice(t.price)}`;
  return `${t.side.toUpperCase()} ${fmtQty(t.quantity)} ${t.ticker} failed: ${t.error ?? "error"}`;
}

function describeWatch(w: WatchlistAction) {
  const verb = w.action === "add" ? "Added" : "Removed";
  if (w.status === "executed") return `${verb} ${w.ticker} ${w.action === "add" ? "to" : "from"} watchlist`;
  return `Watchlist ${w.action} ${w.ticker} failed: ${w.error ?? "error"}`;
}

function Action({ ok, text }: { ok: boolean; text: string }) {
  return (
    <li
      data-testid="chat-action"
      data-status={ok ? "executed" : "failed"}
      className={`tabular border-l-2 px-2 py-0.5 text-[11px] ${ok ? "border-up text-up" : "border-down text-down"}`}
    >
      {text}
    </li>
  );
}

/** A single chat bubble with inline action confirmations. */
export default function ChatMessageView({ msg }: { msg: ChatMessage }) {
  const isUser = msg.role === "user";
  const actions = [
    ...(msg.watchlist_changes ?? []).map((w) => ({ ok: w.status === "executed", text: describeWatch(w) })),
    ...(msg.trades ?? []).map((t) => ({ ok: t.status === "executed", text: describeTrade(t) })),
  ];
  return (
    <div data-testid="chat-message" data-role={msg.role} className={`flex flex-col ${isUser ? "items-end" : "items-start"}`}>
      <span className="mb-0.5 text-[10px] uppercase tracking-widest text-muted">{isUser ? "You" : "FinAlly"}</span>
      <div
        className={`max-w-[92%] whitespace-pre-wrap px-2.5 py-1.5 text-sm ${
          isUser ? "bg-primary/15 text-text" : "border border-line bg-panel-2 text-text"
        }`}
      >
        {msg.message}
      </div>
      {actions.length > 0 && (
        <ul className="mt-1 flex w-[92%] flex-col gap-0.5">
          {actions.map((a, i) => (
            <Action key={i} ok={a.ok} text={a.text} />
          ))}
        </ul>
      )}
    </div>
  );
}
