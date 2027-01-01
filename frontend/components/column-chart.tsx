"use client";

import { useState } from "react";
import { cn } from "@/lib/utils";

export type Series = { key: string; label: string; color: string };
export type Column = { id: string; label: string; title: string; values: Record<string, number>; extra?: string };

const HEIGHT = 160;
const niceTop = (max: number) => {
  const step = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000].find((s) => s * 2 >= max) ?? max / 2;
  return step * 2;
};

/** Columns over time, stacked or side by side, with the same numbers as a table below. */
export function ColumnChart({
  title,
  series,
  columns,
  stacked,
  unit,
}: {
  title: string;
  series: Series[];
  columns: Column[];
  stacked?: boolean;
  unit: string;
}) {
  const [active, setActive] = useState<number | null>(null);
  const totals = columns.map((c) => {
    const values = series.map((s) => c.values[s.key]);
    return stacked ? values.reduce((a, b) => a + b, 0) : Math.max(...values);
  });
  const top = niceTop(Math.max(1, ...totals));
  const shown = active === null ? null : columns[active];
  const every = Math.ceil(columns.length / 6);

  return (
    <figure className="min-w-0">
      <figcaption className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <span className="font-semibold">{title}</span>
        <span className="flex flex-wrap gap-x-4 text-sm text-muted-foreground">
          {series.map((s) => (
            <span key={s.key} className="inline-flex items-center gap-1.5">
              <span aria-hidden className={cn("size-2.5 rounded-sm", s.color)} />
              {s.label}
            </span>
          ))}
        </span>
      </figcaption>
      <div className="relative mt-4 grid grid-cols-[2.25rem_1fr]" onPointerLeave={() => setActive(null)}>
        <div aria-hidden className="relative text-right text-xs text-muted-foreground tabular-nums" style={{ height: HEIGHT }}>
          {[top, top / 2, 0].map((v) => (
            <span key={v} className="absolute right-2 -translate-y-1/2" style={{ top: HEIGHT * (1 - v / top) }}>
              {v.toLocaleString()}
            </span>
          ))}
        </div>
        <div className="relative" style={{ height: HEIGHT }}>
          {[0, 0.5, 1].map((y) => (
            <span key={y} aria-hidden className="absolute inset-x-0 border-t" style={{ top: HEIGHT * y }} />
          ))}
          <div className="absolute inset-0 flex">
            {columns.map((c, n) => (
              <button
                key={c.id}
                type="button"
                aria-label={`${c.title}: ${series.map((s) => `${c.values[s.key]} ${s.label.toLowerCase()}`).join(", ")}${c.extra ? `, ${c.extra}` : ""}`}
                onPointerEnter={() => setActive(n)}
                onFocus={() => setActive(n)}
                onBlur={() => setActive(null)}
                className={cn(
                  "flex h-full min-w-0 flex-1 cursor-default justify-center",
                  active === n && "bg-foreground/5",
                )}
              >
                <span
                  className={cn(
                    "flex h-full w-3/4 min-w-0 items-end justify-center gap-0.5",
                    stacked && "flex-col-reverse items-center justify-start",
                  )}
                >
                  {series.map((s) => {
                    const value = c.values[s.key];
                    if (!value) return null;
                    const last = !stacked || series.findLast((x) => c.values[x.key])?.key === s.key;
                    return (
                      <span
                        key={s.key}
                        className={cn("w-full max-w-6", stacked && "shrink-0", s.color, last && "rounded-t")}
                        style={{ height: Math.max((HEIGHT * value) / top - (stacked && !last ? 2 : 0), 2) }}
                      />
                    );
                  })}
                </span>
              </button>
            ))}
          </div>
          {shown && active !== null && (
            <div
              role="presentation"
              className="pointer-events-none absolute bottom-full z-10 mb-1 w-max max-w-56 -translate-x-1/2 rounded-md border bg-card px-3 py-2 text-sm shadow-md"
              style={{ left: `clamp(5rem, ${(100 * (active + 0.5)) / columns.length}%, calc(100% - 5rem))` }}
            >
              <p className="text-muted-foreground">{shown.title}</p>
              {series.map((s) => (
                <p key={s.key} className="flex items-center gap-2">
                  <span aria-hidden className={cn("h-0.5 w-3", s.color)} />
                  <span className="font-semibold tabular-nums">{shown.values[s.key].toLocaleString()}</span>
                  <span className="text-muted-foreground">{s.label.toLowerCase()}</span>
                </p>
              ))}
              {shown.extra && <p className="text-muted-foreground">{shown.extra}</p>}
            </div>
          )}
        </div>
        <span />
        <div aria-hidden className="mt-1.5 flex text-xs text-muted-foreground">
          {columns.map((c, n) => (
            <span key={c.id} className="flex min-w-0 flex-1 justify-center whitespace-nowrap">
              {/* Counted from the right, so that the latest one always has its label. */}
              {(columns.length - 1 - n) % every === 0 && <span className="w-0 overflow-visible text-center [&>span]:inline-block [&>span]:-translate-x-1/2"><span>{c.label}</span></span>}
            </span>
          ))}
        </div>
      </div>
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-muted-foreground">Show as a table</summary>
        <div className="mt-2 max-h-72 overflow-auto">
          <table className="w-full text-left tabular-nums">
            <thead>
              <tr className="border-b">
                <th className="py-1 pr-4 font-medium">{unit}</th>
                {series.map((s) => (
                  <th key={s.key} className="py-1 pr-4 font-medium">
                    {s.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {columns.toReversed().map((c) => (
                <tr key={c.id} className="border-b last:border-0">
                  <td className="py-1 pr-4">{c.title}</td>
                  {series.map((s) => (
                    <td key={s.key} className="py-1 pr-4">
                      {c.values[s.key].toLocaleString()}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
