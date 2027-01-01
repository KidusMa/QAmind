"use client";

import { useState } from "react";
import { cn } from "@/lib/utils";
import { Details } from "../ui/details";
import { DataTableView, Frame, Legend, niceTop, PLOT_HEIGHT, Tip, type Series } from "./parts";

export type Column = { id: string; label: string; title: string; values: Record<string, number>; extra?: string };

/** Columns over time, stacked or side by side. Series can be switched off, and the same numbers are in a table. */
export function ColumnChart({
  title,
  series,
  columns,
  stacked,
  share,
  unit,
  onOpen,
}: {
  title: string;
  series: Series[];
  columns: Column[];
  stacked?: boolean;
  /** Draw each column as parts of 100 percent. Only for stacked columns. */
  share?: boolean;
  unit: string;
  /** What a click on a column does. */
  onOpen?: (id: string) => void;
}) {
  const [active, setActive] = useState<number | null>(null);
  const [hidden, setHidden] = useState<ReadonlySet<string>>(new Set());
  const visible = series.filter((s) => !hidden.has(s.key));
  const sum = (c: Column) => visible.reduce((total, s) => total + c.values[s.key], 0);
  const highest = Math.max(1, ...columns.map((c) => (stacked ? sum(c) : Math.max(0, ...visible.map((s) => c.values[s.key])))));
  const top = share ? 100 : niceTop(highest);
  const height = (c: Column, value: number) => (share ? (100 * value) / (sum(c) || 1) : value) * (PLOT_HEIGHT / top);
  const shown = active === null ? null : columns[active];

  return (
    <figure aria-label={title} className="min-w-0">
      <Legend
        series={series}
        hidden={hidden}
        onToggle={(key) => {
          const next = new Set(hidden);
          if (!next.delete(key)) next.add(key);
          if (next.size < series.length) setHidden(next); // at least one stays
        }}
      />
      <Frame top={top} suffix={share ? "%" : ""} labels={columns.map((c) => ({ id: c.id, label: c.label }))} onLeave={() => setActive(null)}>
        <div className="absolute inset-0 flex">
          {columns.map((c, n) => {
            const Tag = onOpen ? "button" : "div";
            return (
              <Tag
                key={c.id}
                {...(onOpen ? { type: "button" as const, onClick: () => onOpen(c.id) } : { role: "img", tabIndex: 0 })}
                aria-label={`${c.title}: ${series.map((s) => `${c.values[s.key]} ${s.label.toLowerCase()}`).join(", ")}${c.extra ? `, ${c.extra}` : ""}`}
                onPointerEnter={() => setActive(n)}
                onFocus={() => setActive(n)}
                onBlur={() => setActive(null)}
                className={cn(
                  "flex h-full min-w-0 flex-1 items-end justify-center rounded-md px-0.5 transition-[background-color,opacity] outline-offset-0",
                  active === n && "bg-foreground/5",
                  active !== null && active !== n && "opacity-55",
                )}
              >
                <span
                  className={cn(
                    "flex w-3/4 min-w-0 origin-bottom animate-grow-y items-end justify-center gap-0.5 stagger",
                    stacked && "flex-col-reverse items-center justify-start",
                  )}
                  style={{ "--i": n } as React.CSSProperties}
                >
                  {visible.map((s) => {
                    const value = c.values[s.key];
                    if (!value) return null;
                    const last = !stacked || visible.findLast((x) => c.values[x.key])?.key === s.key;
                    return (
                      <span
                        key={s.key}
                        className={cn("w-full max-w-6 transition-[height] duration-300", stacked && "shrink-0", s.color, last && "rounded-t")}
                        style={{ height: Math.max(height(c, value) - (stacked && !last ? 2 : 0), 2), marginBottom: stacked && !last ? 2 : 0 }}
                      />
                    );
                  })}
                </span>
              </Tag>
            );
          })}
        </div>
        {shown && active !== null && (
          <Tip at={(active + 0.5) / columns.length} title={shown.title} extra={shown.extra}>
            {visible.map((s) => ({
              ...s,
              value:
                shown.values[s.key].toLocaleString() +
                (share && sum(shown) ? ` (${Math.round((100 * shown.values[s.key]) / sum(shown))}%)` : ""),
            }))}
          </Tip>
        )}
      </Frame>
      <Details summary="Show as a table" className="mt-3 text-sm" summaryClassName="font-normal text-muted-foreground">
        <DataTableView
          unit={unit}
          heads={series.map((s) => s.label)}
          rows={columns.toReversed().map((c) => ({ id: c.id, title: c.title, cells: series.map((s) => c.values[s.key]) }))}
        />
      </Details>
    </figure>
  );
}
