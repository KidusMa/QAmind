"use client";

import { cn } from "@/lib/utils";

export type Series = { key: string; label: string; color: string };

export const PLOT_HEIGHT = 176;

/** The top of an axis: a round number that also gives a whole number halfway. */
export const niceTop = (max: number) => {
  const step = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000].find((s) => s * 2 >= max);
  return (step ?? Math.ceil(max / 2)) * 2;
};

/** Names the colours. Each name is a switch for its series. */
export function Legend({
  series,
  hidden,
  onToggle,
}: {
  series: Series[];
  hidden: ReadonlySet<string>;
  onToggle: (key: string) => void;
}) {
  return (
    <div role="group" aria-label="Series" className="-mx-2 flex flex-wrap text-sm">
      {series.map((s) => (
        <button
          key={s.key}
          type="button"
          aria-pressed={!hidden.has(s.key)}
          onClick={() => onToggle(s.key)}
          className={cn(
            "inline-flex min-h-8 items-center gap-1.5 rounded-md px-2 text-muted-foreground transition-[background-color,opacity] hover:bg-muted",
            hidden.has(s.key) && "line-through opacity-60",
          )}
        >
          <span aria-hidden className={cn("size-2.5 rounded-[3px]", s.color)} />
          {s.label}
        </button>
      ))}
    </div>
  );
}

/** The axes and grid of a chart over time. Whatever is inside is drawn on the plot. */
export function Frame({
  top,
  suffix = "",
  labels,
  onLeave,
  children,
}: {
  top: number;
  suffix?: string;
  labels: { id: string; label: string }[];
  onLeave: () => void;
  children: React.ReactNode;
}) {
  const every = Math.ceil(labels.length / 6);
  return (
    <div className="mt-4 grid grid-cols-[2.5rem_1fr]" onPointerLeave={onLeave}>
      <div aria-hidden className="relative text-right text-xs text-muted-foreground" style={{ height: PLOT_HEIGHT }}>
        {[top, top / 2, 0].map((v) => (
          <span key={v} className="absolute right-2.5 -translate-y-1/2" style={{ top: PLOT_HEIGHT * (1 - v / top) }}>
            {v.toLocaleString()}
            {suffix}
          </span>
        ))}
      </div>
      <div className="relative" style={{ height: PLOT_HEIGHT }}>
        {[0, 0.5, 1].map((y) => (
          <span key={y} aria-hidden className="absolute inset-x-0 border-t" style={{ top: PLOT_HEIGHT * y }} />
        ))}
        {children}
      </div>
      <span />
      <div aria-hidden className="mt-2 flex text-xs text-muted-foreground">
        {labels.map((c, n) => (
          <span key={c.id} className="flex min-w-0 flex-1 justify-center whitespace-nowrap">
            {/* Counted from the right, so that the latest one always has its label. */}
            {(labels.length - 1 - n) % every === 0 && (
              <span className="w-0 overflow-visible">
                <span className="inline-block -translate-x-1/2">{c.label}</span>
              </span>
            )}
          </span>
        ))}
      </div>
    </div>
  );
}

/** The box beside the pointer. `at` is its place along the chart, from 0 to 1. */
export function Tip({
  at,
  title,
  extra,
  children,
}: {
  at: number;
  title: string;
  extra?: string;
  children: (Series & { value: string })[];
}) {
  return (
    <div
      role="presentation"
      className="pointer-events-none absolute bottom-full z-10 mb-1 w-max max-w-60 -translate-x-1/2 rounded-lg border bg-raised px-3 py-2 text-sm shadow-lift transition-[left] duration-150"
      style={{ left: `clamp(5.5rem, ${100 * at}%, calc(100% - 5.5rem))` }}
    >
      <p className="text-xs text-muted-foreground">{title}</p>
      {children.map((s) => (
        <p key={s.key} className="flex items-center gap-2">
          <span aria-hidden className={cn("h-0.5 w-3 rounded-full", s.color)} />
          <span className="font-semibold">{s.value}</span>
          <span className="text-muted-foreground">{s.label.toLowerCase()}</span>
        </p>
      ))}
      {extra && <p className="text-muted-foreground">{extra}</p>}
    </div>
  );
}

export function DataTableView({
  unit,
  heads,
  rows,
}: {
  unit: string;
  heads: string[];
  rows: { id: string; title: string; cells: number[] }[];
}) {
  return (
    <div className="mt-2 max-h-72 overflow-auto" tabIndex={0} role="group" aria-label="Numbers as a table">
      <table className="w-full text-left">
        <thead>
          <tr className="border-b">
            {[unit, ...heads].map((h) => (
              <th key={h} className="py-1.5 pr-4 font-medium">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y">
          {rows.map((r) => (
            <tr key={r.id}>
              <td className="py-1.5 pr-4">{r.title}</td>
              {r.cells.map((value, n) => (
                <td key={n} className="py-1.5 pr-4">
                  {value.toLocaleString()}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
