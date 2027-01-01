"use client";

import { useId, useState } from "react";
import { Details } from "../ui/details";
import { DataTableView, Frame, niceTop, PLOT_HEIGHT, Tip } from "./parts";

export type Point = { id: string; label: string; title: string; value: number };

/** One number over time. The crosshair follows the pointer or the arrow keys. */
export function LineChart({ title, name, unit, points, tone = "failed" }: { title: string; name: string; unit: string; points: Point[]; tone?: "failed" | "passed" }) {
  const [active, setActive] = useState<number | null>(null);
  const id = useId().replace(/\W/g, "");
  const color = `var(--chart-${tone})`;
  const top = niceTop(Math.max(1, ...points.map((p) => p.value)));
  const x = (n: number) => (100 * (n + 0.5)) / points.length;
  const y = (value: number) => PLOT_HEIGHT * (1 - value / top);
  const line = points.map((p, n) => `${n ? "L" : "M"}${x(n)},${y(p.value)}`).join("");
  const last = points.length - 1;
  const at = active ?? last;

  return (
    <figure aria-label={title} className="min-w-0">
      <Frame top={top} labels={points} onLeave={() => setActive(null)}>
        <svg
          viewBox={`0 0 100 ${PLOT_HEIGHT}`}
          preserveAspectRatio="none"
          aria-hidden
          className="absolute inset-0 size-full overflow-visible"
        >
          <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor={color} stopOpacity="0.2" />
            <stop offset="1" stopColor={color} stopOpacity="0" />
          </linearGradient>
          <path d={`${line}L${x(last)},${PLOT_HEIGHT}L${x(0)},${PLOT_HEIGHT}Z`} fill={`url(#${id})`} className="animate-fade" />
          <path
            d={line}
            pathLength={1}
            fill="none"
            stroke={color}
            strokeWidth="2"
            strokeLinejoin="round"
            strokeLinecap="round"
            vectorEffect="non-scaling-stroke"
          />
        </svg>
        {active !== null && (
          <span aria-hidden className="absolute inset-y-0 w-px bg-input" style={{ left: `${x(at)}%` }} />
        )}
        <span
          aria-hidden
          className="absolute size-2.5 -translate-1/2 rounded-full ring-2 ring-card transition-[left,top] duration-150"
          style={{ left: `${x(at)}%`, top: y(points[at].value), background: color }}
        />
        <div
          role="slider"
          tabIndex={0}
          aria-label={title}
          aria-valuemin={0}
          aria-valuemax={last}
          aria-valuenow={at}
          aria-valuetext={`${points[at].title}: ${points[at].value} ${name.toLowerCase()}`}
          className="absolute inset-0 rounded-md"
          onFocus={() => setActive(at)}
          onBlur={() => setActive(null)}
          onKeyDown={(e) => {
            const step = { ArrowLeft: -1, ArrowRight: 1, ArrowDown: -1, ArrowUp: 1 }[e.key];
            if (!step) return;
            e.preventDefault();
            setActive(Math.min(last, Math.max(0, at + step)));
          }}
          onPointerMove={(e) => {
            const box = e.currentTarget.getBoundingClientRect();
            const n = Math.floor(((e.clientX - box.left) / box.width) * points.length);
            setActive(Math.min(last, Math.max(0, n)));
          }}
        />
        {active !== null && (
          <Tip at={x(at) / 100} title={points[at].title}>
            {[{ key: "value", label: name, color: tone === "failed" ? "bg-chart-failed" : "bg-chart-passed", value: points[at].value.toLocaleString() }]}
          </Tip>
        )}
      </Frame>
      <Details summary="Show as a table" className="mt-3 text-sm" summaryClassName="font-normal text-muted-foreground">
        <DataTableView
          unit={unit}
          heads={[name]}
          rows={points.toReversed().map((p) => ({ id: p.id, title: p.title, cells: [p.value] }))}
        />
      </Details>
    </figure>
  );
}
