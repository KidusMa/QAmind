"use client";

import { ArrowRight, Check, CircleAlert, Info, SlidersHorizontal, TrendingUp, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ColumnChart } from "@/components/charts/column-chart";
import { LineChart } from "@/components/charts/line-chart";
import type { Series } from "@/components/charts/parts";
import { useProject } from "@/components/layout/project-frame";
import { Page, PageHeader } from "@/components/shared/page";
import { LiveDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Segmented } from "@/components/ui/segmented";
import { Loading, Skeleton } from "@/components/ui/skeleton";
import { LoadError, StaleNote } from "@/components/ui/states";
import { Timeline } from "@/features/activity/timeline";
import { RiskLabel } from "@/features/changes/risk";
import { OutcomeLabel } from "@/features/runs/outcome";
import { useApi, type AuditEvent, type DashboardData } from "@/lib/api";
import { cn, day, plural, when } from "@/lib/utils";
import { Board, type Widget } from "./board";
import { insightsFrom, type Insight } from "./insights";
import { Kpis } from "./kpis";
import { Lessons } from "./lessons";
import { Readiness } from "./readiness";

const RESULTS: Series[] = [
  { key: "failed", label: "Failed", color: "bg-chart-failed" },
  { key: "passed", label: "Passed", color: "bg-chart-passed" },
  { key: "blocked", label: "Blocked", color: "bg-chart-blocked" },
];
const DEFECTS: Series[] = [
  { key: "found", label: "Found", color: "bg-chart-failed" },
  { key: "closed", label: "Closed", color: "bg-chart-passed" },
];
const AGENTS: Record<string, string> = {
  requirements: "Requirement findings",
  design_review: "Design findings",
  failures: "Causes of failures",
  bug_reports: "Bug reports",
  duplicates: "Duplicates",
  regression: "Chosen tests",
  performance: "Performance findings",
  security: "Security findings",
  visual: "Visual findings",
};

export function DashboardPage() {
  const project = useProject();
  const [updated, setUpdated] = useState<number | null>(null);
  const [editing, setEditing] = useState(false);
  const { data, error } = useApi<DashboardData>(`${project.path}/dashboard`, {
    refreshInterval: (latest) => (latest?.agents_active || latest?.runs_active ? 3000 : 30_000),
    onSuccess: () => setUpdated(Date.now()),
  });
  if (!data) {
    return <Page>{error ? <LoadError error={error} /> : <DashboardSkeleton />}</Page>;
  }

  const widgets: Widget[] = [
    {
      id: "readiness",
      title: "Release readiness",
      wide: true,
      content: <Readiness data={data} settings={project.isOwner ? `${project.path}/settings` : undefined} />,
    },
    { id: "kpis", title: "Key numbers", wide: true, content: <Kpis data={data} path={project.path} /> },
    { id: "runs", title: "Test runs", content: <RunsChart data={data} /> },
    { id: "defects", title: "Bugs per week", content: <DefectsChart data={data} /> },
    { id: "insights", title: "What stands out", content: <Insights insights={insightsFrom(data)} /> },
    { id: "change", title: "Latest change", content: <LatestChange change={data.change} /> },
    { id: "failures", title: "Tests that fail now", content: <Failures failures={data.failures} /> },
    { id: "activity", title: "Recent events", content: <Events data={data} /> },
    { id: "unstable", title: "Unstable tests", content: <Unstable tests={data.unstable} /> },
    { id: "agreement", title: "How often the agents are right", content: <Agreement data={data} /> },
  ];

  return (
    <Page>
      <PageHeader title="Dashboard" description={<Freshness at={updated} busy={data.agents_active + data.runs_active > 0} />}>
        <Button variant={editing ? "default" : "outline"} size="sm" aria-pressed={editing} onClick={() => setEditing(!editing)}>
          {editing ? <Check /> : <SlidersHorizontal />} {editing ? "Done" : "Customize"}
        </Button>
      </PageHeader>
      <StaleNote error={error} />
      <Board name={`qamind:dashboard:${project.id}`} widgets={widgets} editing={editing} />
    </Page>
  );
}

/** How old the numbers are. It ticks on its own, so the rest of the page stays still. */
function Freshness({ at, busy }: { at: number | null; busy: boolean }) {
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 5000);
    return () => clearInterval(timer);
  }, []);
  const seconds = at && now && now > at ? Math.round((now - at) / 5000) * 5 : 0;
  return (
    <span className="inline-flex items-center gap-2 text-sm">
      <LiveDot />
      <span>
        Live, updated {seconds < 5 ? "just now" : `${seconds} seconds ago`}
        {busy && ". Something is running, so this refreshes every 3 seconds"}
      </span>
    </span>
  );
}

function RunsChart({ data }: { data: DashboardData }) {
  const project = useProject();
  const router = useRouter();
  const [scale, setScale] = useState<"count" | "share">("count");
  return (
    <Card className="p-5">
      <CardHeader title="Test runs" className="mb-3">
        {data.runs.length > 0 && (
          <Segmented
            label="Show as"
            value={scale}
            onChange={setScale}
            options={[
              { value: "count", label: "Tests" },
              { value: "share", label: "Percent" },
            ]}
          />
        )}
      </CardHeader>
      {data.runs.length ? (
        <ColumnChart
          title="Test runs"
          unit="Run"
          stacked
          share={scale === "share"}
          series={RESULTS}
          onOpen={(id) => router.push(`${project.path}/runs/${id}`)}
          columns={data.runs.map((r) => ({
            id: r.id,
            label: String(r.number),
            title: `Run ${r.number}, ${when(r.created_at)}`,
            values: { failed: r.failed, passed: r.passed, blocked: r.blocked },
          }))}
        />
      ) : (
        <Nothing href={`${project.path}/tests`} link="Choose tests to run">
          No run has finished yet.
        </Nothing>
      )}
    </Card>
  );
}

function DefectsChart({ data }: { data: DashboardData }) {
  const project = useProject();
  const [view, setView] = useState<"flow" | "open">("flow");
  const any = data.defects.some((w) => w.found || w.closed || w.open);
  return (
    <Card className="p-5">
      <CardHeader title="Bugs per week" className="mb-3">
        {any && (
          <Segmented
            label="Show"
            value={view}
            onChange={setView}
            options={[
              { value: "flow", label: "Found and closed" },
              { value: "open", label: "Open" },
            ]}
          />
        )}
      </CardHeader>
      {!any && (
        <Nothing href={`${project.path}/bugs`} link="Go to bugs">
          No bugs yet.
        </Nothing>
      )}
      {any && view === "flow" && (
        <ColumnChart
          title="Bugs per week"
          unit="Week"
          series={DEFECTS}
          columns={data.defects.map((w) => ({
            id: w.week,
            label: day(w.week),
            title: `Week of ${day(w.week)}`,
            values: { found: w.found, closed: w.closed },
            extra: `${w.open} open at the end`,
          }))}
        />
      )}
      {any && view === "open" && (
        <LineChart
          title="Open bugs at the end of each week"
          name="Open"
          unit="Week"
          points={data.defects.map((w) => ({ id: w.week, label: day(w.week), title: `Week of ${day(w.week)}`, value: w.open }))}
        />
      )}
    </Card>
  );
}

const TONES = {
  good: { icon: TrendingUp, color: "bg-primary-soft text-primary" },
  bad: { icon: CircleAlert, color: "bg-destructive-soft text-destructive" },
  warning: { icon: TriangleAlert, color: "bg-medium-soft text-medium" },
  neutral: { icon: Info, color: "bg-muted text-muted-foreground" },
};

function Insights({ insights }: { insights: Insight[] }) {
  const project = useProject();
  return (
    <Card className="p-5">
      <CardHeader title="What stands out" description="Worked out from the numbers on this page." />
      {insights.length === 0 && (
        <p className="mt-4 text-sm text-muted-foreground">Nothing yet. This fills up as you run tests and review documents.</p>
      )}
      <ul className="-mx-2 mt-3">
        {insights.map((i) => {
          const { icon: Icon, color } = TONES[i.tone];
          return (
            <li key={i.title}>
              <Link
                href={project.path + (i.href ?? "/dashboard")}
                className="group flex gap-3 rounded-lg p-2.5 text-sm transition-colors hover:bg-muted"
              >
                <span className={cn("grid size-8 shrink-0 place-items-center rounded-lg", color)}>
                  <Icon aria-hidden className="size-4" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="font-medium">{i.title}</span>
                  <span className="block break-words text-muted-foreground">{i.detail}</span>
                </span>
                <ArrowRight
                  aria-hidden
                  className="mt-1 size-4 shrink-0 -translate-x-1 text-muted-foreground opacity-0 transition group-hover:translate-x-0 group-hover:opacity-100"
                />
              </Link>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

function LatestChange({ change }: { change: DashboardData["change"] }) {
  const project = useProject();
  return (
    <Card className="p-5">
      <CardHeader title="Latest change" />
      {change ? (
        <div className="mt-3">
          <Link href={`${project.path}/changes/${change.id}`} className="text-lg font-medium break-words text-primary hover:underline">
            {change.title}
          </Link>
          <p className="mt-3 flex justify-between text-sm">
            <RiskLabel score={change.risk} level={change.level} />
          </p>
          <span aria-hidden className="mt-2 block h-2 overflow-hidden rounded-full bg-muted">
            <span
              className={cn(
                "block h-full origin-left animate-grow-x rounded-full",
                { high: "bg-chart-failed", medium: "bg-chart-blocked", low: "bg-chart-passed" }[change.level],
              )}
              style={{ width: `${change.risk}%` }}
            />
          </span>
          <p className="mt-4 text-sm text-muted-foreground">
            QAMind recommends {change.chosen} of {plural(change.tests, "test")} for it.
          </p>
        </div>
      ) : (
        <Nothing href={`${project.path}/changes`} link="Add a change">
          Add a code change to see its risk and which tests to run.
        </Nothing>
      )}
    </Card>
  );
}

function Failures({ failures }: { failures: DashboardData["failures"] }) {
  const project = useProject();
  return (
    <Card className="p-5">
      <CardHeader title="Tests that fail now" />
      {failures.length === 0 && <p className="mt-2 text-sm text-muted-foreground">None.</p>}
      <ul className="mt-1 divide-y">
        {failures.map((f) => (
          <li key={`${f.run_id}-${f.number}`} className="py-3 text-sm last:pb-0">
            <div className="flex items-start justify-between gap-4">
              <Link href={`${project.path}/runs/${f.run_id}`} className="min-w-0 font-medium break-words hover:text-primary hover:underline">
                {f.title}
              </Link>
              <OutcomeLabel outcome={f.outcome} />
            </div>
            <p className="mt-0.5 break-words text-muted-foreground">
              TC-{f.number} in run {f.run_number}. {f.message}
            </p>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** Owners see the project's activity. Others may not, so they see what is on this page already. */
function Events({ data }: { data: DashboardData }) {
  const project = useProject();
  const { data: events } = useApi<AuditEvent[]>(project.isOwner ? `${project.path}/activity` : null, {
    refreshInterval: 30_000,
  });
  const fromRuns = data.runs
    .toReversed()
    .slice(0, 6)
    .map((r) => ({
      id: r.number,
      action: "run.started",
      target: `run ${r.number}, with ${plural(r.failed, "failure")}`,
      created_at: r.created_at,
      user: { id: "", name: "The team", email: "" },
    }));
  const shown = project.isOwner ? events?.slice(0, 6) : fromRuns;
  return (
    <Card className="p-5">
      <CardHeader title="Recent events" className="mb-4">
        {project.isOwner && (
          <Link href={`${project.path}/activity`} className="text-sm text-primary hover:underline">
            See all
          </Link>
        )}
      </CardHeader>
      {!shown && (
        <Loading className="grid gap-4">
          {[0, 1, 2, 3].map((n) => (
            <div key={n} className="flex items-center gap-3">
              <Skeleton className="size-8 rounded-full" />
              <Skeleton className="h-3.5 flex-1" />
            </div>
          ))}
        </Loading>
      )}
      {shown?.length === 0 && <p className="text-sm text-muted-foreground">Nothing has happened yet.</p>}
      {!!shown?.length && <Timeline events={shown} relative />}
    </Card>
  );
}

function Unstable({ tests }: { tests: DashboardData["unstable"] }) {
  const most = Math.max(1, ...tests.map((t) => t.turns));
  return (
    <Card className="p-5">
      <CardHeader title="Unstable tests" description="They went back and forth between passing and failing." />
      {tests.length === 0 && <p className="mt-3 text-sm text-muted-foreground">None in the last ten runs.</p>}
      <ul className="mt-3 grid gap-3">
        {tests.map((t) => (
          <li key={t.number} className="text-sm break-words">
            {t.title}
            <span className="mt-1 flex items-center gap-3 text-xs text-muted-foreground">
              <span aria-hidden className="h-1.5 rounded-full bg-chart-blocked" style={{ width: `${(40 * t.turns) / most}%` }} />
              TC-{t.number}, changed {t.turns} times
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Agreement({ data }: { data: DashboardData }) {
  return (
    <Card aria-label="How often the agents are right" className="p-5">
      <CardHeader
        title="How often the agents are right"
        description="Counted from the Right and Wrong buttons, and from bug reports that you confirm or reject."
      />
      {data.agreement.length === 0 && <p className="mt-3 text-sm text-muted-foreground">Nobody has judged anything yet.</p>}
      <ul className="mt-4 grid gap-4">
        {data.agreement.map((a) => {
          const share = Math.round((100 * a.right) / (a.right + a.wrong));
          return (
            <li key={a.agent} className="text-sm">
              <span className="flex items-baseline justify-between gap-4">
                {AGENTS[a.agent]}
                <span>
                  <span className="font-semibold">{share}%</span>
                  <span className="text-muted-foreground">
                    {" "}
                    right, {a.right} of {a.right + a.wrong}
                  </span>
                </span>
              </span>
              <Progress value={share} className="mt-1.5" />
            </li>
          );
        })}
      </ul>
      <Lessons />
    </Card>
  );
}

function Nothing({ href, link, children }: { href: string; link: string; children: string }) {
  return (
    <p className="mt-2 text-sm text-muted-foreground">
      {children}{" "}
      <Link href={href} className="text-primary underline underline-offset-4">
        {link}
      </Link>
    </p>
  );
}

function DashboardSkeleton() {
  return (
    <Loading className="grid gap-5">
      <Skeleton className="h-9 w-48" />
      <Skeleton className="h-52 rounded-xl" />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-3">
        {[0, 1, 2, 3, 4, 5].map((n) => (
          <Skeleton key={n} className="h-36 rounded-xl" />
        ))}
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Skeleton className="h-72 rounded-xl" />
        <Skeleton className="h-72 rounded-xl" />
      </div>
    </Loading>
  );
}
