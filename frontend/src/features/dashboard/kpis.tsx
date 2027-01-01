"use client";

import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import Link from "next/link";
import { Sparkline } from "@/components/charts/small";
import { LiveDot } from "@/components/ui/badge";
import { interactive } from "@/components/ui/card";
import { CountUp } from "@/components/ui/count-up";
import { Progress } from "@/components/ui/progress";
import { Tooltip } from "@/components/ui/tooltip";
import type { DashboardData } from "@/lib/api";
import { cn, percent, plural } from "@/lib/utils";
import { rateOf, totalOf } from "./insights";

type Kpi = {
  label: string;
  value: number | null;
  suffix?: string;
  note: string;
  about: string;
  href: string;
  change?: { by: number; since: string; upIsGood: boolean };
  trend?: number[];
  meter?: number;
  live?: boolean;
};

export function Kpis({ data, path }: { data: DashboardData; path: string }) {
  const runs = data.runs.filter((r) => totalOf(r) > 0);
  const [last, before] = [runs.at(-1), runs.at(-2)];
  const [week, lastWeek] = [data.defects.at(-1), data.defects.at(-2)];
  const working = data.agents_active + data.runs_active;

  const kpis: Kpi[] = [
    {
      label: "Pass rate",
      value: last ? rateOf(last) : null,
      suffix: "%",
      note: last ? `${last.passed} of ${plural(totalOf(last), "test")} in run ${last.number}` : "Run some tests first",
      about: "The share of tests that passed in the latest finished run.",
      href: last ? `/runs/${last.id}` : "/runs",
      change: last && before && { by: rateOf(last) - rateOf(before), since: `run ${before.number}`, upIsGood: true },
      trend: runs.map(rateOf),
    },
    {
      label: "Open bugs",
      value: data.open_bugs,
      note: "Drafts and confirmed",
      about: "Bugs that nobody has fixed or rejected yet.",
      href: "/bugs",
      change: week && lastWeek && { by: week.open - lastWeek.open, since: "last week", upIsGood: false },
      trend: data.defects.map((d) => d.open),
    },
    {
      label: "Requirements with a test",
      value: data.coverage && percent(data.coverage.covered, data.coverage.total),
      suffix: "%",
      note: data.coverage ? `${data.coverage.covered} of ${data.coverage.total}` : "Analyze a requirements document first",
      about: "How many of the requirements in your analyzed documents at least one test refers to.",
      href: data.coverage ? "/tests" : "",
      meter: data.coverage ? percent(data.coverage.covered, data.coverage.total) : undefined,
    },
    {
      label: "Accessibility of designs",
      value: data.accessibility,
      note: data.accessibility === null ? "Review a design first" : "Of 100, average of the latest reviews",
      about: "The accessibility score of each design’s latest review, averaged.",
      href: "/designs",
      meter: data.accessibility ?? undefined,
    },
    {
      label: "Certainty about causes",
      value: data.confidence,
      suffix: "%",
      note: data.confidence === null ? "Investigate a failure first" : "The agent’s own estimate",
      about: "How sure the agent is, on average, about the causes it named in bug reports. It is an estimate, not a measurement.",
      href: "/bugs",
      meter: data.confidence ?? undefined,
    },
    {
      label: "Working right now",
      value: working,
      note: `${plural(data.agents_active, "agent")}, ${plural(data.runs_active, "test run")}`,
      about: "Agents and test runs that are busy at this moment.",
      href: "/runs",
      live: working > 0,
    },
  ];

  return (
    <ul className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-3">
      {kpis.map((k, n) => (
        <li key={k.label} className="animate-rise stagger" style={{ "--i": n } as React.CSSProperties}>
          <Tooltip text={k.about}>
            <Link
              href={path + k.href}
              onPointerMove={interactive.onPointerMove}
              className={cn(interactive.className, "flex h-full min-h-36 flex-col p-4 sm:p-5")}
            >
              <span className="flex items-start justify-between gap-2 text-sm text-muted-foreground">
                {k.label}
                {k.live !== undefined && <LiveDot on={k.live} className="mt-1.5" />}
              </span>
              <span className="mt-1 flex flex-wrap items-baseline gap-x-2.5">
                {k.value === null ? (
                  <span className="text-2xl font-semibold text-muted-foreground">Not known</span>
                ) : (
                  <span className="text-3xl font-semibold tracking-tight sm:text-4xl">
                    <CountUp value={k.value} suffix={k.suffix} />
                  </span>
                )}
                {k.change && <Change {...k.change} />}
              </span>
              <span className="mt-1 text-xs text-muted-foreground sm:text-sm">{k.note}</span>
              <span className="mt-auto block pt-3">
                {k.trend && <Sparkline values={k.trend} className="mr-1 text-chart-passed" />}
                {k.meter !== undefined && <Progress value={k.meter} />}
              </span>
            </Link>
          </Tooltip>
        </li>
      ))}
    </ul>
  );
}

function Change({ by, since, upIsGood }: NonNullable<Kpi["change"]>) {
  const Icon = by > 0 ? ArrowUpRight : by < 0 ? ArrowDownRight : Minus;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-0.5 text-xs font-medium whitespace-nowrap",
        by === 0 ? "text-muted-foreground" : by > 0 === upIsGood ? "text-primary" : "text-destructive",
      )}
    >
      <Icon aria-hidden className="size-3.5" />
      {by === 0 ? "Same as" : `${Math.abs(by)} ${by > 0 ? "more than" : "less than"}`} {since}
    </span>
  );
}
