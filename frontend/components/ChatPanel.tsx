"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { sendChat } from "@/lib/api";
import type { ChatMessage, ChatResponse } from "@/lib/types";
import ChatMessageView from "./ChatMessageView";

interface ChatPanelProps {
  onResponse: (response: ChatResponse) => void;
}

/** Collapsible AI assistant sidebar. */
export default function ChatPanel({ onResponse }: ChatPanelProps) {
  const [open, setOpen] = useState(true);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const nextId = useRef(0);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [messages, loading]);

  const push = (msg: Omit<ChatMessage, "id">) =>
    setMessages((prev) => [...prev, { ...msg, id: nextId.current++ }]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const text = input.trim();
    if (!text || loading) return;
    setInput("");
    push({ role: "user", message: text });
    setLoading(true);
    try {
      const res = await sendChat(text);
      push({ role: "assistant", ...res });
      onResponse(res);
    } catch (err) {
      push({ role: "assistant", message: `Error: ${(err as Error).message}` });
    } finally {
      setLoading(false);
    }
  };

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="w-8 shrink-0 border-l border-line bg-panel text-[11px] font-semibold uppercase tracking-[0.2em] text-accent [writing-mode:vertical-rl]"
      >
        AI Assistant
      </button>
    );
  }

  return (
    <aside className="flex w-[360px] shrink-0 flex-col border-l border-line bg-panel">
      <header className="flex h-7 shrink-0 items-center justify-between border-b border-line px-2">
        <h2 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-accent">AI Assistant</h2>
        <button type="button" aria-label="Collapse chat" onClick={() => setOpen(false)} className="text-xs text-muted hover:text-text">
          &raquo;
        </button>
      </header>
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-2">
        {messages.length === 0 && (
          <p className="text-xs text-muted">
            Ask about your portfolio, or tell me to trade, e.g. &quot;Buy 5 AAPL&quot; or &quot;Add PYPL to my watchlist&quot;.
          </p>
        )}
        {messages.map((m) => (
          <ChatMessageView key={m.id} msg={m} />
        ))}
        {loading && (
          <div data-testid="chat-loading" className="flex items-center gap-1 text-xs text-muted">
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent [animation-delay:150ms]" />
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent [animation-delay:300ms]" />
            <span className="ml-1">Thinking</span>
          </div>
        )}
        <div ref={endRef} />
      </div>
      <form onSubmit={submit} className="flex shrink-0 gap-1 border-t border-line p-2">
        <input
          data-testid="chat-input"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Message FinAlly"
          className="min-w-0 flex-1 border border-line bg-bg px-2 py-1.5 text-sm outline-none focus:border-primary"
        />
        <button
          type="submit"
          data-testid="chat-send"
          disabled={loading}
          className="bg-secondary px-3 text-xs font-semibold uppercase text-white hover:brightness-125 disabled:opacity-50"
        >
          Send
        </button>
      </form>
    </aside>
  );
}
