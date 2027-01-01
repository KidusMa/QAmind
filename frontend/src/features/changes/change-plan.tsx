"use client";

import { Play, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import {
  api,
  CATEGORIES,
  isActive,
  messageOf,
  useApi,
  type Change,
  type PlanLevel,
  type PlannedTest,
  type RegressionPlan,
  type Run,
} from "@/lib/api";
import { useTitle } from "@/lib/hooks";
import { plural, when } from "@/lib/utils";
import { useProject } from "@/components/layout/project-frame";
import { OutcomeBar, Ring } from "@/components/charts/small";
import { AgentLog, AgentProgress, REGRESSION_STEPS, RulesNote } from "@/components/shared/agent-steps";
import { Judge } from "@/components/shared/judge";
import { Page, PageHeader } from "@/components/shared/page";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Details } from "@/components/ui/details";
import { Checkbox, FormError } from "@/components/ui/field";
import { DetailSkeleton } from "@/components/ui/skeleton";
import { LoadError } from "@/components/ui/states";
import { Counts, RUN_STATUS } from "@/features/runs/outcome";
import { RiskLabel } from "./risk";

const LEVELS: { level: PlanLevel; title: string; hint: string }[] = [
  { level: "must", title: "Must run", hint: "Close to what changed." },
  { level: "should", title: "Should run", hint: "May depend on it." },
  { level: "optional", title: "Can wait", hint: "No sign that this change affects them." },
];
const TYPES = { browser: "browser", api: "API", manual: "manual" };

const duration = (ms: number) => {
  const seconds = Math.ceil(ms / 1000);
  return seconds < 90 ? plural(seconds, "second") : plural(Math.round(seconds / 60), "minute");
};

export function ChangePlan({ changeId }: { changeId: string }) {
  const project = useProject();
  const path = `${project.path}/changes/${changeId}`;
  const { data: change, error, mutate } = useApi<Change>(path, {
    refreshInterval: (latest) =>
      isActive(latest?.plan.status) ? 1000 : latest?.runs.some((r) => isActive(r.status)) ? 2000 : 0,
  });
  const [failure, setFailure] = useState("");
  useTitle(change?.title);
  if (!change) {
    return error ? <LoadError error={error} className="mx-auto my-16 w-full max-w-lg" /> : <DetailSkeleton />;
  }
  const { plan } = change;

  async function again() {
    setFailure("");
    try {
      await mutate(await api<Change>(`${path}/plan`, "POST"), { revalidate: false });
    } catch (e) {
      setFailure(messageOf(e));
    }
  }

  return (
    <Page>
      <PageHeader
        title={change.title}
        description={
          <span className="text-sm">
            Change {change.number}, {when(change.created_at)}
            {change.pipeline && `, from the pipeline ${change.pipeline}`}
            {change.url && (
              <>
                {", "}
                <a href={change.url} target="_blank" rel="noreferrer" className="text-primary underline underline-offset-4">
                  see the change
                </a>
              </>
            )}
          </span>
        }
      >
        {project.canEdit && !isActive(plan.status) && (
          <Button variant="outline" onClick={again}>
            <RefreshCw /> Plan again
          </Button>
        )}
      </PageHeader>
      <FormError>{failure || plan.error}</FormError>
      {isActive(plan.status) && (
        <Card className="p-5">
          <AgentProgress steps={plan.steps} labels={REGRESSION_STEPS} title="Planning the tests" />
        </Card>
      )}
      {plan.result && (
        <>
          <Impact plan={plan.result} files={change.files} rules={plan.engine === "rules"} />
          <Runs runs={change.runs} />
          <Suite key={plan.id} plan={plan.result} change={change} />
          {plan.result.gaps.length > 0 && (
            <Card className="mt-6 p-5">
              <CardHeader title="Not covered by any test" />
              <ul className="mt-3 grid gap-3 text-sm">
                {plan.result.gaps.map((g, n) => (
                  <li key={n} className="break-words">
                    <span className="font-medium">{g.title}</span>
                    <span className="block max-w-prose text-muted-foreground">{g.reason}</span>
                  </li>
                ))}
              </ul>
            </Card>
          )}
          <AgentLog steps={plan.steps} engine={plan.engine} labels={REGRESSION_STEPS} />
        </>
      )}
    </Page>
  );
}

const TONES = { high: "bad", medium: "warning", low: "good" } as const;

function Impact({ plan, files, rules }: { plan: RegressionPlan; files: Change["files"]; rules: boolean }) {
  const { risk } = plan;
  return (
    <>
      {rules && (
        <RulesNote>
          The tests were chosen by shared words, addresses in the code, and what failed before. Fixed rules don&apos;t
          understand the code. Add an AI model key on the server for a real impact analysis.
        </RulesNote>
      )}
      <p className="max-w-prose">{plan.summary}</p>
      {plan.notes.map((n) => (
        <p key={n} className="mt-2 max-w-prose text-sm text-medium">
          {n}
        </p>
      ))}
      <div className="mt-6 grid items-start gap-5 lg:grid-cols-2">
        <Card aria-label="Risk" className="animate-rise p-5">
          <div className="flex items-center gap-5">
            <Ring value={risk.score} tone={TONES[risk.level]} size={92} label={`Risk ${risk.score} of 100`}>
              <p className="text-2xl font-semibold tracking-tight">{risk.score}</p>
            </Ring>
            <div>
              <h2 className="font-semibold tracking-tight">Risk</h2>
              <RiskLabel score={risk.score} level={risk.level} />
            </div>
          </div>
          <ul className="mt-4 divide-y text-sm">
            {risk.factors.map((f, n) => (
              <li key={n} className="flex justify-between gap-4 py-2">
                <span className="min-w-0 break-words">{f.title}</span>
                <span className="text-muted-foreground">+{f.points}</span>
              </li>
            ))}
          </ul>
        </Card>
        <Card className="animate-rise p-5 stagger" style={{ "--i": 1 } as React.CSSProperties}>
          <CardHeader title="What it can affect" />
          {plan.areas.length === 0 && <p className="mt-2 text-sm text-muted-foreground">Nothing in particular was found.</p>}
          <ul className="mt-3 grid gap-4 text-sm">
            {plan.areas.map((a, n) => (
              <li key={n}>
                <span className="font-medium">{a.name}</span>
                <span className="block break-words">{a.effect}</span>
                {a.files.length > 0 && (
                  <span className="mt-1 block font-mono text-xs break-all text-muted-foreground">
                    {a.files.slice(0, 4).join(", ")}
                    {a.files.length > 4 && ` and ${a.files.length - 4} more`}
                  </span>
                )}
              </li>
            ))}
          </ul>
          {plan.dependencies.length > 0 && (
            <div className="mt-5 border-t pt-4 text-sm">
              <h3 className="font-medium">Packages</h3>
              <ul className="mt-1 grid gap-1">
                {plan.dependencies.map((d, n) => (
                  <li key={n} className="break-words">
                    <span className="font-mono">{d.name}</span>{" "}
                    {d.old && d.new ? `from ${d.old} to ${d.new}` : d.new ? `added, ${d.new}` : "removed"}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <Details summary={plural(files.length, "changed file")} className="mt-5 border-t pt-4 text-sm">
            <ul className="mt-2 grid gap-1 font-mono text-xs">
              {files.map((f) => (
                <li key={f.path} className="flex justify-between gap-4">
                  <span className="min-w-0 break-all">
                    {f.path}
                    {f.status !== "changed" && <span className="font-sans text-muted-foreground"> ({f.status})</span>}
                  </span>
                  <span className="whitespace-nowrap text-muted-foreground">
                    +{f.added} -{f.removed}
                  </span>
                </li>
              ))}
            </ul>
          </Details>
        </Card>
      </div>
    </>
  );
}

function Runs({ runs }: { runs: Run[] }) {
  const project = useProject();
  if (!runs.length) return null;
  return (
    <Card className="mt-5 p-5">
      <CardHeader title="Runs for this change" />
      <ul className="mt-2 divide-y">
        {runs.map((r) => (
          <li key={r.id} className="grid gap-x-6 gap-y-2 py-3 last:pb-0 sm:grid-cols-[1fr_auto] sm:items-center">
            <span>
              <Link href={`${project.path}/runs/${r.id}`} className="font-medium hover:text-primary hover:underline">
                Run {r.number}
              </Link>
              <span className="text-sm text-muted-foreground">
                {" "}
                {when(r.created_at)}, {RUN_STATUS[r.status]}
              </span>
            </span>
            <span className="grid gap-1.5 sm:w-52">
              <OutcomeBar counts={r.counts} />
              <Counts counts={r.counts} />
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Suite({ plan, change }: { plan: RegressionPlan; change: Change }) {
  const project = useProject();
  const router = useRouter();
  const [picked, setPicked] = useState<ReadonlySet<string>>(
    () => new Set(plan.tests.filter((t) => t.level !== "optional").map((t) => t.id)),
  );
  const [changing, setChanging] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!plan.tests.length) return null;

  const automated = plan.tests.filter((t) => t.type !== "manual");
  const chosen = automated.filter((t) => picked.has(t.id));
  const running = chosen.filter((t) => changing || !t.changes_data);
  const leftOut = chosen.length - running.length;
  const time = (tests: PlannedTest[]) => tests.reduce((sum, t) => sum + (t.duration_ms ?? 0), 0);
  const [mine, all] = [time(running), time(automated)];

  function pick(tests: PlannedTest[], on: boolean) {
    const next = new Set(picked);
    for (const t of tests) {
      if (on) next.add(t.id);
      else next.delete(t.id);
    }
    setPicked(next);
  }

  async function run() {
    setBusy(true);
    setError("");
    try {
      const started = await api<Run>(`${project.path}/runs`, "POST", {
        ids: running.map((t) => t.id),
        include_changes: changing,
        retries: 1,
        parallel: 2,
        change_id: change.id,
      });
      router.push(`${project.path}/runs/${started.id}`);
    } catch (e) {
      setError(messageOf(e));
      setBusy(false);
    }
  }

  return (
    <section aria-label="Regression suite" className="mt-8">
      <h2 className="text-lg font-semibold tracking-tight">Tests to run, in this order</h2>
      <div className="mt-3 overflow-clip rounded-xl border bg-card shadow-card">
        <div className="glass sticky top-14 z-10 flex flex-wrap items-center justify-between gap-x-6 gap-y-3 border-b px-5 py-3">
          <div className="text-sm">
            <p>
              {running.length} of {plural(automated.length, "automated test")} chosen
              {mine > 0 && duration(mine) !== duration(all) && `, about ${duration(mine)} instead of ${duration(all)} one after another`}
            </p>
            {automated.some((t) => t.changes_data) && (
              <label className="mt-1 flex items-start gap-2">
                <Checkbox
                  className="mt-0.5"
                  checked={changing}
                  onChange={(e) => setChanging(e.target.checked)}
                />
                <span>
                  Include tests that change data
                  {leftOut > 0 && <span className="text-medium"> ({leftOut} of the chosen ones are left out now)</span>}
                </span>
              </label>
            )}
          </div>
          {project.canEdit && (
            <Button onClick={run} busy={busy} disabled={!running.length}>
              {!busy && <Play />} Run {plural(running.length, "test")}
            </Button>
          )}
        </div>
        <div className="px-5 empty:hidden [&>p]:py-2">
          <FormError>{error}</FormError>
        </div>
        {LEVELS.map(({ level, title, hint }) => {
          const tests = plan.tests.filter((t) => t.level === level);
          if (!tests.length) return null;
          const on = tests.every((t) => picked.has(t.id));
          return (
            <Details
              key={level}
              open={level !== "optional"}
              className="border-b last:border-0"
              summaryClassName="rounded-none bg-muted/60 px-5 py-2.5"
              summary={
                <>
                  {title} ({tests.length})<span className="text-sm font-normal text-muted-foreground"> {hint}</span>
                </>
              }
            >
              <label className="flex items-center gap-3 border-b px-5 py-2 text-sm text-muted-foreground">
                <Checkbox
                  checked={on}
                  onChange={(e) => pick(tests, e.target.checked)}
                />
                All of these
              </label>
              <ul className="divide-y">
                {tests.map((t) => (
                  <li key={t.id} className="flex items-start gap-3 px-5 py-3">
                    <Checkbox
                      aria-label={`Select TC-${t.number}`}
                      className="mt-0.5"
                      checked={picked.has(t.id)}
                      onChange={(e) => pick([t], e.target.checked)}
                    />
                    <div className="min-w-0 flex-1">
                      <p className="font-medium break-words">{t.title}</p>
                      <p className="text-sm text-muted-foreground">
                        TC-{t.number}, {CATEGORIES[t.category].toLowerCase()}, {TYPES[t.type]}
                        {t.changes_data && ", changes data"}
                        {t.type === "manual" && ", for a person to carry out"}
                      </p>
                      {t.reasons.length > 0 && <p className="mt-1 text-sm break-words">{t.reasons.join(". ")}</p>}
                      {level !== "optional" && (
                        <Judge
                          agent="regression"
                          subject={`“${t.title}” matters for a change to ${files(change)}`}
                          question="Does it belong here?"
                          answers={["Yes", "No"]}
                        />
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </Details>
          );
        })}
      </div>
    </section>
  );
}

/** Names the change by its files, so that what was learned applies to the next change of them. */
function files(change: Change): string {
  const names = change.files.filter((f) => f.kind !== "docs" && f.kind !== "tests").map((f) => f.path);
  return names.slice(0, 5).join(", ") || change.title;
}
