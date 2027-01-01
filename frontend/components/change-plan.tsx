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
import { plural, when } from "@/lib/utils";
import { AgentLog, AgentProgress, REGRESSION_STEPS } from "./agent-steps";
import { Judge } from "./judge";
import { Counts, RUN_STATUS } from "./outcome";
import { useProject } from "./project-frame";
import { RiskLabel } from "./risk";
import { Button } from "./ui/button";
import { FormError } from "./ui/field";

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
  if (!change) {
    return (
      <p className="p-8 text-muted-foreground" role="status">
        {error ? error.message : "Loading…"}
      </p>
    );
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
    <main className="mx-auto w-full max-w-5xl px-4 py-8 sm:px-6">
      <p className="text-sm text-muted-foreground">
        <Link href={`${project.path}/changes`} className="text-primary hover:underline">
          Regression
        </Link>{" "}
        / Change {change.number}
      </p>
      <div className="mt-1 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-tight break-words">{change.title}</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {when(change.created_at)}
            {change.pipeline && `, from the pipeline ${change.pipeline}`}
            {change.url && (
              <>
                {", "}
                <a href={change.url} target="_blank" rel="noreferrer" className="text-primary underline underline-offset-4">
                  see the change
                </a>
              </>
            )}
          </p>
        </div>
        {project.canEdit && !isActive(plan.status) && (
          <Button variant="outline" onClick={again}>
            <RefreshCw /> Plan again
          </Button>
        )}
      </div>
      <FormError>{failure || plan.error}</FormError>
      {isActive(plan.status) && (
        <section className="mt-6 rounded-lg border bg-card p-5">
          <AgentProgress steps={plan.steps} labels={REGRESSION_STEPS} title="Planning the tests" />
        </section>
      )}
      {plan.result && (
        <>
          <Impact plan={plan.result} files={change.files} rules={plan.engine === "rules"} />
          <Runs runs={change.runs} />
          <Suite key={plan.id} plan={plan.result} change={change} />
          {plan.result.gaps.length > 0 && (
            <section className="mt-8">
              <h2 className="text-lg font-semibold">Not covered by any test</h2>
              <ul className="mt-2 grid gap-3">
                {plan.result.gaps.map((g, n) => (
                  <li key={n} className="break-words">
                    {g.title}
                    <span className="block max-w-prose text-sm text-muted-foreground">{g.reason}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          <AgentLog steps={plan.steps} engine={plan.engine} labels={REGRESSION_STEPS} />
        </>
      )}
    </main>
  );
}

function Impact({ plan, files, rules }: { plan: RegressionPlan; files: Change["files"]; rules: boolean }) {
  return (
    <>
      {rules && (
        <p className="mt-6 rounded-md border border-input bg-card px-4 py-3 text-sm">
          Chosen by fixed rules: shared words, addresses in the code, and what failed before. They don&apos;t understand
          the code. Add an AI model key on the server for a real impact analysis.
        </p>
      )}
      <p className="mt-6 max-w-prose">{plan.summary}</p>
      {plan.notes.map((n) => (
        <p key={n} className="mt-2 max-w-prose text-sm text-medium">
          {n}
        </p>
      ))}
      <div className="mt-6 grid items-start gap-x-10 gap-y-6 md:grid-cols-2">
        <section aria-label="Risk">
          <h2 className="text-lg font-semibold">
            <RiskHeading plan={plan} />
          </h2>
          <ul className="mt-2 text-sm">
            {plan.risk.factors.map((f, n) => (
              <li key={n} className="flex justify-between gap-4 border-b py-1.5 last:border-0">
                <span className="min-w-0 break-words">{f.title}</span>
                <span className="text-muted-foreground tabular-nums">+{f.points}</span>
              </li>
            ))}
          </ul>
        </section>
        <section>
          <h2 className="text-lg font-semibold">What it can affect</h2>
          <ul className="mt-2 grid gap-3 text-sm">
            {plan.areas.map((a, n) => (
              <li key={n}>
                <span className="font-medium">{a.name}</span>
                <span className="block break-words">{a.effect}</span>
                {a.files.length > 0 && (
                  <span className="block font-mono text-xs break-all text-muted-foreground">
                    {a.files.slice(0, 4).join(", ")}
                    {a.files.length > 4 && ` and ${a.files.length - 4} more`}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      </div>
      {plan.dependencies.length > 0 && (
        <section className="mt-6 text-sm">
          <h2 className="text-lg font-semibold">Packages</h2>
          <ul className="mt-1 grid gap-1">
            {plan.dependencies.map((d, n) => (
              <li key={n} className="break-words">
                <span className="font-mono">{d.name}</span>{" "}
                {d.old && d.new ? `from ${d.old} to ${d.new}` : d.new ? `added, ${d.new}` : "removed"}
              </li>
            ))}
          </ul>
        </section>
      )}
      <details className="mt-6 text-sm">
        <summary className="cursor-pointer font-medium">{plural(files.length, "changed file")}</summary>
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
      </details>
    </>
  );
}

const RiskHeading = ({ plan }: { plan: RegressionPlan }) => (
  <span className="flex flex-wrap items-baseline justify-between gap-x-4">
    Risk <RiskLabel score={plan.risk.score} level={plan.risk.level} />
  </span>
);

function Runs({ runs }: { runs: Run[] }) {
  const project = useProject();
  if (!runs.length) return null;
  return (
    <section className="mt-8">
      <h2 className="text-lg font-semibold">Runs for this change</h2>
      <ul className="mt-2 divide-y rounded-lg border bg-card">
        {runs.map((r) => (
          <li key={r.id} className="flex flex-wrap items-baseline justify-between gap-x-6 px-5 py-3">
            <span>
              <Link href={`${project.path}/runs/${r.id}`} className="font-medium text-primary hover:underline">
                Run {r.number}
              </Link>
              <span className="text-sm text-muted-foreground">
                {" "}
                {when(r.created_at)}, {RUN_STATUS[r.status]}
              </span>
            </span>
            <Counts counts={r.counts} />
          </li>
        ))}
      </ul>
    </section>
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
      <h2 className="text-lg font-semibold">Tests to run, in this order</h2>
      <div className="mt-3 rounded-lg border bg-card">
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 border-b px-5 py-3">
          <div className="text-sm">
            <p>
              {running.length} of {plural(automated.length, "automated test")} chosen
              {mine > 0 && duration(mine) !== duration(all) && `, about ${duration(mine)} instead of ${duration(all)} one after another`}
            </p>
            {automated.some((t) => t.changes_data) && (
              <label className="mt-1 flex items-start gap-2">
                <input
                  type="checkbox"
                  className="mt-0.5 size-4 accent-primary"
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
            <Button onClick={run} disabled={busy || !running.length}>
              <Play /> Run {plural(running.length, "test")}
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
            <details key={level} open={level !== "optional"} className="border-b last:border-0">
              <summary className="cursor-pointer bg-muted px-5 py-2">
                <span className="font-medium">
                  {title} ({tests.length})
                </span>
                <span className="text-sm text-muted-foreground"> {hint}</span>
              </summary>
              <label className="flex items-center gap-3 border-b px-5 py-2 text-sm text-muted-foreground">
                <input
                  type="checkbox"
                  className="size-4 accent-primary"
                  checked={on}
                  onChange={(e) => pick(tests, e.target.checked)}
                />
                All of these
              </label>
              <ul className="divide-y">
                {tests.map((t) => (
                  <li key={t.id} className="flex items-start gap-3 px-5 py-3">
                    <input
                      type="checkbox"
                      aria-label={`Select TC-${t.number}`}
                      className="mt-1 size-4 accent-primary"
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
            </details>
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
