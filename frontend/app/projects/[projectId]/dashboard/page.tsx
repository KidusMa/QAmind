"use client";

import { Check, HelpCircle, X } from "lucide-react";
import Link from "next/link";
import { ColumnChart, type Series } from "@/components/column-chart";
import { Lessons } from "@/components/lessons";
import { OutcomeLabel } from "@/components/outcome";
import { useProject } from "@/components/project-frame";
import { RiskLabel } from "@/components/risk";
import { FormError } from "@/components/ui/field";
import { useApi, type DashboardData } from "@/lib/api";
import { cn, plural, when } from "@/lib/utils";

const VERDICTS = {
  ready: { text: "Ready to release", icon: Check, color: "text-primary" },
  not_ready: { text: "Not ready to release", icon: X, color: "text-destructive" },
  unknown: { text: "Not enough known to release", icon: HelpCircle, color: "text-medium" },
};
const STATES = {
  passed: { label: "Met:", icon: Check, color: "text-primary" },
  failed: { label: "Not met:", icon: X, color: "text-destructive" },
  unknown: { label: "Not known:", icon: HelpCircle, color: "text-medium" },
};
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
};

const day = (iso: string) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

export default function DashboardPage() {
  const project = useProject();
  const { data, error } = useApi<DashboardData>(`${project.path}/dashboard`, {
    refreshInterval: (latest) => (latest?.agents_active || latest?.runs_active ? 3000 : 30_000),
  });
  if (!data) {
    return (
      <p className="p-8 text-muted-foreground" role="status">
        {error ? error.message : "Loading…"}
      </p>
    );
  }
  const verdict = VERDICTS[data.verdict];
  const share = data.coverage && Math.floor((100 * data.coverage.covered) / data.coverage.total);

  return (
    <main className="mx-auto w-full max-w-5xl px-4 py-8 sm:px-6">
      <h1 className="text-2xl font-semibold tracking-tight">Dashboard</h1>
      <FormError>{error?.message}</FormError>

      <section aria-label="Release readiness" className="mt-6 rounded-lg border bg-card p-5">
        <h2 className={cn("flex items-center gap-2 text-xl font-semibold", verdict.color)}>
          <verdict.icon aria-hidden className="size-5" />
          {verdict.text}
        </h2>
        <ul className="mt-4 grid gap-x-8 gap-y-3 sm:grid-cols-2">
          {data.checks.map((c) => {
            const { label, icon: Icon, color } = STATES[c.state];
            return (
              <li key={c.title} className="flex gap-2.5">
                <Icon className={cn("mt-1 size-4 shrink-0", color)} aria-label={label} />
                <span>
                  {c.title}
                  <span className="block text-sm text-muted-foreground">{c.detail}</span>
                </span>
              </li>
            );
          })}
        </ul>
        {project.isOwner && (
          <p className="mt-4 text-sm text-muted-foreground">
            You set what a release needs under{" "}
            <Link href={`${project.path}/settings`} className="text-primary underline underline-offset-4">
              Settings
            </Link>
            .
          </p>
        )}
      </section>

      <dl className="mt-6 grid grid-cols-2 gap-px overflow-hidden rounded-lg border bg-border sm:grid-cols-3">
        <Tile label="Requirements with a test" value={share === null ? null : `${share}%`}>
          {data.coverage ? `${data.coverage.covered} of ${data.coverage.total}` : "Analyze a requirements document first"}
        </Tile>
        <Tile label="Open bugs" value={data.open_bugs.toLocaleString()}>
          Drafts and confirmed
        </Tile>
        <Tile label="Accessibility of designs" value={data.accessibility === null ? null : String(data.accessibility)}>
          {data.accessibility === null ? "Review a design first" : "Of 100, average of the latest reviews"}
        </Tile>
        <Tile label="Certainty about causes" value={data.confidence === null ? null : `${data.confidence}%`}>
          {data.confidence === null ? "Investigate a failure first" : "The agent’s own estimate, on average"}
        </Tile>
        <Tile label="Agents at work" value={data.agents_active.toLocaleString()}>
          Right now
        </Tile>
        <Tile label="Test runs under way" value={data.runs_active.toLocaleString()}>
          Right now
        </Tile>
      </dl>

      <section className="mt-6 rounded-lg border bg-card p-5">
        <h2 className="font-semibold">Latest change</h2>
        {data.change ? (
          <div className="mt-1 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
            <p className="min-w-0 break-words">
              <Link
                href={`${project.path}/changes/${data.change.id}`}
                className="text-primary underline underline-offset-4"
              >
                {data.change.title}
              </Link>
              <span className="block text-sm text-muted-foreground">
                QAMind recommends {data.change.chosen} of {plural(data.change.tests, "test")} for it.
              </span>
            </p>
            <RiskLabel score={data.change.risk} level={data.change.level} />
          </div>
        ) : (
          <p className="mt-1 text-muted-foreground">
            Add a code change under{" "}
            <Link href={`${project.path}/changes`} className="text-primary underline underline-offset-4">
              Regression
            </Link>{" "}
            to see its risk and which tests to run.
          </p>
        )}
      </section>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <div className="min-w-0 rounded-lg border bg-card p-5">
          {data.runs.length ? (
            <ColumnChart
              title="Test runs"
              unit="Run"
              stacked
              series={RESULTS}
              columns={data.runs.map((r) => ({
                id: r.id,
                label: String(r.number),
                title: `Run ${r.number}, ${when(r.created_at)}`,
                values: { failed: r.failed, passed: r.passed, blocked: r.blocked },
              }))}
            />
          ) : (
            <Empty title="Test runs">No run has finished yet.</Empty>
          )}
        </div>
        <div className="min-w-0 rounded-lg border bg-card p-5">
          {data.defects.some((w) => w.found || w.closed || w.open) ? (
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
          ) : (
            <Empty title="Bugs per week">No bugs yet.</Empty>
          )}
        </div>
      </div>

      <div className="mt-6 grid items-start gap-6 lg:grid-cols-2">
        <section className="rounded-lg border bg-card p-5">
          <h2 className="font-semibold">Tests that fail now</h2>
          {data.failures.length === 0 && <p className="mt-1 text-muted-foreground">None.</p>}
          <ul className="divide-y">
            {data.failures.map((f) => (
              <li key={`${f.run_id}-${f.number}`} className="py-3">
                <div className="flex items-baseline justify-between gap-4">
                  <Link
                    href={`${project.path}/runs/${f.run_id}`}
                    className="min-w-0 break-words text-primary hover:underline"
                  >
                    {f.title}
                  </Link>
                  <OutcomeLabel outcome={f.outcome} />
                </div>
                <p className="text-sm break-words text-muted-foreground">
                  TC-{f.number} in run {f.run_number}. {f.message}
                </p>
              </li>
            ))}
          </ul>
        </section>
        <section className="rounded-lg border bg-card p-5">
          <h2 className="font-semibold">Unstable tests</h2>
          <p className="mt-1 text-sm text-muted-foreground">They went back and forth between passing and failing.</p>
          {data.unstable.length === 0 && <p className="mt-2 text-muted-foreground">None in the last ten runs.</p>}
          <ul className="divide-y">
            {data.unstable.map((t) => (
              <li key={t.number} className="py-3 break-words">
                {t.title}
                <span className="block text-sm text-muted-foreground">
                  TC-{t.number}, changed {t.turns} times
                </span>
              </li>
            ))}
          </ul>
        </section>
      </div>

      <section aria-label="How often the agents are right" className="mt-6 rounded-lg border bg-card p-5">
        <h2 className="font-semibold">How often the agents are right</h2>
        <p className="mt-1 max-w-prose text-sm text-muted-foreground">
          Counted from the Right and Wrong buttons on their results. A bug report counts as right when you confirm it, and
          as wrong when you mark it as not a bug.
        </p>
        {data.agreement.length === 0 && <p className="mt-3 text-muted-foreground">Nobody has judged anything yet.</p>}
        {data.agreement.length > 0 && (
          <ul className="mt-3 divide-y">
            {data.agreement.map((a) => (
              <li key={a.agent} className="flex flex-wrap items-baseline justify-between gap-x-6 py-2">
                <span>{AGENTS[a.agent]}</span>
                <span className="tabular-nums">
                  <span className="font-semibold">{Math.round((100 * a.right) / (a.right + a.wrong))}%</span>
                  <span className="text-sm text-muted-foreground">
                    {" "}
                    right, {a.right} of {a.right + a.wrong}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        )}
        <Lessons />
      </section>
    </main>
  );
}

function Tile({ label, value, children }: { label: string; value: string | null; children: React.ReactNode }) {
  return (
    <div className="flex flex-col bg-card p-4">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-2xl font-semibold">{value ?? <span className="text-muted-foreground">Not known</span>}</dd>
      <dd className="text-sm text-muted-foreground">{children}</dd>
    </div>
  );
}

function Empty({ title, children }: { title: string; children: string }) {
  return (
    <>
      <h2 className="font-semibold">{title}</h2>
      <p className="mt-1 text-muted-foreground">{children}</p>
    </>
  );
}
