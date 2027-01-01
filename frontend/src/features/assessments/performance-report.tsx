"use client";

import { LineChart } from "@/components/charts/line-chart";
import { PERFORMANCE_STEPS, RulesNote } from "@/components/shared/agent-steps";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader } from "@/components/ui/card";
import type { PerformanceReport } from "@/lib/api";
import { plural } from "@/lib/utils";
import { AssessmentDetail, Findings, milliseconds } from "./parts";

const STAGES: Record<string, string> = {
  start: "One user, to compare",
  ramp: "Growing",
  hold: "Full load",
  step: "Step",
  recovery: "Afterwards",
};
const PEAKS: Record<string, (value: number) => string> = {
  cpu: (v) => `processor ${Math.round(100 * v)}%`,
  memory: (v) => `memory ${Math.round(v / 1024 / 1024).toLocaleString()} MB`,
  heap: (v) => `JavaScript memory ${Math.round(v / 1024 / 1024).toLocaleString()} MB`,
  files: (v) => `${v.toLocaleString()} open files`,
  max_files: (v) => `${v.toLocaleString()} files allowed`,
  connections: (v) => `${v.toLocaleString()} database connections`,
  max_connections: (v) => `${v.toLocaleString()} database connections allowed`,
  loop_lag: (v) => `event loop ${Math.round(1000 * v)} ms late`,
};

export function PerformanceDetail({ id }: { id: string }) {
  return (
    <AssessmentDetail<PerformanceReport>
      id={id}
      name="Performance test"
      labels={PERFORMANCE_STEPS}
      working="Testing the performance"
    >
      {(r, a) => <Report r={r} id={id} rules={a.engine === "rules"} />}
    </AssessmentDetail>
  );
}

function Report({ r, id, rules }: { r: PerformanceReport; id: string; rules: boolean }) {
  const main = r.measured.stages[r.main];
  const good = r.verdict === "passed";
  const facts: [string, string, string][] = [
    ["95% of the answers within", milliseconds(main.stats.p95), `Limit ${milliseconds(r.limits.p95_ms)}`],
    ["Errors", `${main.stats.error_rate}%`, `Limit ${r.limits.error_rate}%`],
    ["Requests a second", main.rps.toLocaleString(), `With ${plural(main.users, "user")}`],
    [
      "Within the limits",
      r.capacity ? `up to ${r.capacity.users.toLocaleString()}` : "never",
      r.capacity ? "Users at once, of what was tried" : "At no number of users that was tried",
    ],
  ];
  const requests = Object.entries(main.requests).sort((a, b) => b[1].p95 - a[1].p95);
  const windows = r.measured.windows.filter((w) => w.p95 > 0);
  const peaks = Object.entries(r.resources?.peak ?? {}).map(([k, v]) => PEAKS[k]?.(v) ?? `${k} ${v.toLocaleString()}`);
  return (
    <>
      {rules && (
        <RulesNote>The numbers are measured either way. The recommendations are general ones for each pattern.</RulesNote>
      )}
      <Card aria-label="Result" className="animate-rise p-5">
        <Badge tone={good ? "good" : "bad"}>{good ? "Within the limits" : "Outside the limits"}</Badge>
        <p className="mt-2 max-w-prose">{r.summary}</p>
        <dl className="mt-5 grid grid-cols-2 gap-x-6 gap-y-4 border-t pt-4 lg:grid-cols-4">
          {facts.map(([label, value, hint]) => (
            <div key={label}>
              <dt className="text-sm text-muted-foreground">{label}</dt>
              <dd className="text-xl font-semibold tracking-tight">{value}</dd>
              <dd className="text-sm text-muted-foreground">{hint}</dd>
            </div>
          ))}
        </dl>
        {peaks.length > 0 && <p className="mt-4 text-sm text-muted-foreground">At most: {peaks.join(", ")}.</p>}
      </Card>
      {windows.length > 1 && (
        <Card className="mt-5 p-5">
          <CardHeader title="Answer time during the test" description="95% of the answers were faster, in milliseconds." />
          <LineChart
            title="Answer time during the test"
            name="ms"
            unit="Moment"
            tone={good ? "passed" : "failed"}
            points={windows.map((w) => ({
              id: String(w.at),
              label: `${Math.round(w.at)} s`,
              title: `After ${Math.round(w.at)} s, with ${plural(w.users, "user")}`,
              value: Math.round(w.p95),
            }))}
          />
        </Card>
      )}
      <div className="mt-5 grid gap-5">
        <Numbers
          title="Stages"
          head={["Stage", "Users", "Requests/s", "Half within", "95% within", "Errors"]}
          rows={r.measured.stages.map((s) => [
            STAGES[s.name] ?? s.name,
            s.users.toLocaleString(),
            s.rps.toLocaleString(),
            milliseconds(s.stats.p50),
            milliseconds(s.stats.p95),
            `${s.stats.error_rate}%`,
          ])}
        />
        {requests.length > 0 && (
          <Numbers
            title="Requests, slowest first"
            head={["Request", "Sent", "Half within", "95% within", "Errors"]}
            rows={requests.map(([name, s]) => [
              name,
              s.count.toLocaleString(),
              milliseconds(s.p50),
              milliseconds(s.p95),
              `${s.error_rate}%`,
            ])}
          />
        )}
      </div>
      <Findings assessment={id} agent="performance" findings={r.findings} />
    </>
  );
}

function Numbers({ title, head, rows }: { title: string; head: string[]; rows: string[][] }) {
  return (
    <Card className="min-w-0 overflow-clip">
      <CardHeader title={title} className="px-5 pt-4 pb-3" />
      <div className="overflow-x-auto" tabIndex={0} role="group" aria-label={title}>
        <table className="w-full text-sm">
          <thead className="border-y bg-muted/50 text-xs text-muted-foreground">
            <tr>
              {head.map((h, n) => (
                <th key={h} className={n ? "px-3 py-2 text-right font-medium whitespace-nowrap last:pr-5" : "py-2 pr-3 pl-5 text-left font-medium"}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y">
            {rows.map((cells, r) => (
              <tr key={r}>
                {cells.map((c, n) => (
                  <td key={n} className={n ? "px-3 py-2 text-right whitespace-nowrap tabular-nums last:pr-5" : "min-w-44 py-2 pr-3 pl-5 break-words"}>
                    {c}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
