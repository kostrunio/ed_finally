import type { ReactNode } from "react";

interface PanelProps {
  title: string;
  right?: ReactNode;
  className?: string;
  children: ReactNode;
}

/** Titled bordered box used for every terminal section. */
export default function Panel({ title, right, className = "", children }: PanelProps) {
  return (
    <section className={`flex min-h-0 flex-col border border-line bg-panel ${className}`}>
      <header className="flex h-7 shrink-0 items-center justify-between border-b border-line px-2">
        <h2 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-accent">{title}</h2>
        {right}
      </header>
      <div className="min-h-0 flex-1">{children}</div>
    </section>
  );
}
