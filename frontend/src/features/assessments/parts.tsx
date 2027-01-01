"use client";

import { Bug, Eye, FileDown, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useProject } from "@/components/layout/project-frame";
import { AgentLog, AgentProgress } from "@/components/shared/agent-steps";
import { Confirm } from "@/components/shared/confirm";
import { Judge } from "@/components/shared/judge";
import { Page, PageHeader } from "@/components/shared/page";
import { Badge, LiveDot, type Tone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DataTable, type Column } from "@/components/ui/data-table";
import { FormError } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { DetailSkeleton, TableSkeleton } from "@/components/ui/skeleton";
import { LoadError, StaleNote } from "@/components/ui/states";
import {
  api,
  isActive,
  messageOf,
  useApi,
  type Assessment,
  type AssessmentAgent,
  type AssessmentSummary,
  type BugSummary,
  type Finding,
  type FindingSeverity,
} from "@/lib/api";
import { useTitle } from "@/lib/hooks";
import { ago, cn, plural, when } from "@/lib/utils";

export const SEVERITIES: Record<FindingSeverity, { label: string; tone: Tone }> = {
  critical: { label: "Critical", tone: "bad" },
  high: { label: "High", tone: "bad" },
  medium: { label: "Medium", tone: "warning" },
  low: { label: "Low", tone: "neutral" },
  info: { label: "Info", tone: "neutral" },
};
const ORDER = Object.keys(SEVERITIES) as FindingSeverity[];

/** “2 critical, 1 high”, without the ones that are 0. */
export const countsInWords = (counts: Partial<Record<FindingSeverity, number>>) =>
  ORDER.filter((s) => counts[s])
    .map((s) => `${counts[s]} ${SEVERITIES[s].label.toLowerCase()}`)
    .join(", ") || "no findings";

export function useAssessments(agent: AssessmentAgent) {
  const project = useProject();
  return useApi<AssessmentSummary[]>(`${project.path}/assessments?agent=${agent}`, {
    refreshInterval: (latest) => (latest?.some((a) => isActive(a.status)) ? 2000 : 0),
  });
}

/** The page with everything that one of these agents has done. */
export function AssessmentList({
  agent,
  section,
  title,
  description,
  start,
  result,
  empty,
  above,
}: {
  agent: AssessmentAgent;
  section: string;
  title: string;
  description: string;
  start: React.ReactNode;
  result: { header: string; cell: (a: AssessmentSummary) => React.ReactNode };
  empty: React.ReactNode;
  above?: React.ReactNode;
}) {
  const project = useProject();
  const { data, error, mutate } = useAssessments(agent);
  const columns: Column<AssessmentSummary>[] = [
    {
      id: "title",
      header: title,
      sort: (a) => a.number,
      cell: (a) => (
        <>
          <Link
            href={`${project.path}/${section}/${a.id}`}
            className="font-medium break-words hover:text-primary hover:underline"
          >
            {a.title}
          </Link>
          <p className="mt-0.5 text-muted-foreground">
            Number {a.number}
            {a.created_by && `, by ${a.created_by}`}
          </p>
        </>
      ),
    },
    {
      id: "result",
      header: result.header,
      cell: (a) =>
        isActive(a.status) ? (
          <Badge>
            <LiveDot /> Working
          </Badge>
        ) : a.status === "failed" ? (
          <Badge>Not finished</Badge>
        ) : (
          result.cell(a)
        ),
    },
    {
      id: "when",
      header: "Started",
      className: "max-md:hidden whitespace-nowrap text-muted-foreground",
      sort: (a) => a.created_at,
      cell: (a) => (
        <time dateTime={a.created_at} title={when(a.created_at)}>
          {ago(a.created_at)}
        </time>
      ),
    },
  ];
  return (
    <Page>
      <PageHeader title={title} description={description}>
        {project.canEdit && !!data?.length && start}
      </PageHeader>
      {above}
      {!data && (error ? <LoadError error={error} /> : <TableSkeleton />)}
      {data && <StaleNote error={error} />}
      {data?.length === 0 && empty}
      {!!data?.length && (
        <DataTable
          label={title}
          rows={data}
          columns={columns}
          actions={
            project.canEdit
              ? (a) => !isActive(a.status) && <DeleteButton assessment={a} onDone={() => mutate()} />
              : undefined
          }
        />
      )}
    </Page>
  );
}

function DeleteButton({ assessment: a, onDone }: { assessment: AssessmentSummary; onDone: () => Promise<unknown> }) {
  const project = useProject();
  return (
    <Confirm
      trigger={
        <Button variant="ghost" size="icon-sm" aria-label={`Delete ${a.title}, number ${a.number}`}>
          <Trash2 />
        </Button>
      }
      title={`Delete “${a.title}”?`}
      description="It no longer counts as evidence for a release. This can't be undone."
      action="Delete"
      done="Deleted"
      onConfirm={async () => {
        await api(`${project.path}/assessments/${a.id}`, "DELETE");
        await onDone();
      }}
    />
  );
}

/** One result: its progress while the agent works, and then what `children` makes of the report. */
export function AssessmentDetail<Result extends { notes?: string[] }>({
  id,
  name,
  labels,
  working,
  only,
  children,
}: {
  id: string;
  name: string;
  labels: Record<string, string>;
  working: string;
  /** Which of the steps this one has. */
  only?: (step: string, a: Assessment<Result>) => boolean;
  children: (result: Result, a: Assessment<Result>, refresh: (next: Assessment<Result>) => void) => React.ReactNode;
}) {
  const project = useProject();
  const router = useRouter();
  const path = `${project.path}/assessments/${id}`;
  const { data: a, error, mutate } = useApi<Assessment<Result>>(path, {
    refreshInterval: (latest) => (isActive(latest?.status) ? 1500 : 0),
  });
  const [failure, setFailure] = useState("");
  const [busy, setBusy] = useState(false);
  useTitle(a && `${name} ${a.number}`);
  if (!a) {
    return error ? <LoadError error={error} className="mx-auto my-16 w-full max-w-lg" /> : <DetailSkeleton />;
  }
  const active = isActive(a.status);
  const shown = Object.fromEntries(Object.entries(labels).filter(([step]) => !only || only(step, a)));
  const running = a.steps.findLast((s) => s.status === "running");
  const section = a.agent === "sign_off" ? "sign-off" : a.agent;

  async function stop() {
    setBusy(true);
    setFailure("");
    try {
      await api(`${path}/cancel`, "POST");
      await mutate();
    } catch (e) {
      setFailure(messageOf(e));
    }
    setBusy(false);
  }

  return (
    <Page>
      <PageHeader
        title={a.title}
        description={
          <span className="text-sm">
            {name} {a.number}, {when(a.created_at)}
            {a.created_by && `, by ${a.created_by}`}
          </span>
        }
      >
        {active && project.canEdit && (
          <Button variant="outline" onClick={stop} busy={busy}>
            Stop
          </Button>
        )}
        {a.result && (
          <Button variant="outline" asChild>
            <a href={`/api${path}/report.html`}>
              <FileDown /> Export report (HTML)
            </a>
          </Button>
        )}
        {!active && project.canEdit && (
          <DeleteButton assessment={a} onDone={async () => router.push(`${project.path}/${section}`)} />
        )}
      </PageHeader>
      <FormError>{failure || a.error}</FormError>
      {active && (
        <Card className="p-5">
          <AgentProgress steps={a.steps} labels={shown} title={working} />
          {running && <Live detail={running.detail} />}
        </Card>
      )}
      {a.result && (
        <>
          {children(a.result, a, (next) => mutate(next, { revalidate: false }))}
          {!!a.result.notes?.length && (
            <ul className="mt-6 grid max-w-prose gap-1.5 text-sm text-muted-foreground">
              {a.result.notes.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          )}
        </>
      )}
      {!active && a.steps.length > 0 && <AgentLog steps={a.steps} engine={a.engine} labels={labels} />}
    </Page>
  );
}

/** What the load generator and the security checks report while they work. */
function Live({ detail }: { detail: Record<string, number | string> }) {
  const facts = [
    detail.users !== undefined && plural(Number(detail.users), "user"),
    detail.requests !== undefined && `${plural(Number(detail.requests), "request")} sent`,
    detail.p95 !== undefined && `95% of the answers within ${milliseconds(Number(detail.p95))}`,
  ].filter(Boolean);
  if (!facts.length) return null;
  return <p className="mt-4 border-t pt-4 text-sm text-muted-foreground">{facts.join(", ")}</p>;
}

export const milliseconds = (ms: number) => (ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`);

const SOURCES: Record<Finding["source"], string> = {
  measured: "Measured in the running application",
  pattern: "Found by a pattern in the code",
  advisory: "From a public list of vulnerabilities",
  model: "Judged by the AI model",
};

/** Findings to read, judge and turn into bugs. */
export function Findings({
  assessment,
  agent,
  findings,
  categoryOf,
  marks,
}: {
  assessment: string;
  agent: "performance" | "security" | "visual";
  findings: Finding[];
  categoryOf?: (f: Finding) => string;
  /** For findings with numbers in a picture: which one is chosen, and how to show it there. */
  marks?: { selected: string | null; show: (key: string) => void };
}) {
  const [severity, setSeverity] = useState("all");
  const shown = findings.filter((f) => severity === "all" || f.severity === severity);
  const present = ORDER.filter((s) => findings.some((f) => f.severity === s));
  return (
    <section aria-label="Findings" className="mt-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold tracking-tight">{findings.length ? plural(findings.length, "finding") : "No findings"}</h2>
        {present.length > 1 && (
          <Select
            aria-label="Severity"
            className="w-44"
            value={severity}
            onChange={setSeverity}
            options={[
              { value: "all", label: "Every severity" },
              ...present.map((s) => ({ value: s, label: SEVERITIES[s].label })),
            ]}
          />
        )}
      </div>
      <ul className="mt-3 grid gap-3">
        {shown.map((f) => (
          <li key={f.key} id={`finding-${f.key}`} className="scroll-my-4">
            <Card className={cn("p-5", marks?.selected === f.key && "outline-3 outline-marker")}>
              <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
                <h3 className="min-w-0 flex-1 font-medium break-words">
                  {marks && <span className="text-muted-foreground tabular-nums">{findings.indexOf(f) + 1}. </span>}
                  {f.title}
                </h3>
                <Badge tone={SEVERITIES[f.severity].tone}>{SEVERITIES[f.severity].label}</Badge>
              </div>
              <p className="mt-0.5 text-sm break-all text-muted-foreground">
                {[f.place, categoryOf?.(f), f.weakness].filter(Boolean).join(", ")}
              </p>
              <p className="mt-2 max-w-prose text-sm break-words">{f.detail}</p>
              {f.evidence && (
                <pre className="mt-3 overflow-x-auto rounded-lg border bg-muted/60 px-3 py-2 font-mono text-xs whitespace-pre-wrap [overflow-wrap:anywhere]">
                  {f.evidence}
                </pre>
              )}
              {f.recommendation && (
                <p className="mt-3 max-w-prose text-sm break-words">
                  <span className="font-medium">What to do: </span>
                  {f.recommendation}
                </p>
              )}
              <div className="mt-3 flex flex-wrap items-end justify-between gap-x-6 gap-y-2 border-t pt-2">
                <Judge agent={agent} subject={f.subject} question="Is this right?" />
                <div className="flex flex-wrap items-end gap-2">
                  {marks && (
                    <Button size="sm" variant="outline" onClick={() => marks.show(f.key)} aria-label={`Show “${f.title}” in the pictures`}>
                      <Eye /> Show
                    </Button>
                  )}
                  <ReportBug path={assessment} finding={f} />
                </div>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">{SOURCES[f.source]}</p>
            </Card>
          </li>
        ))}
      </ul>
    </section>
  );
}

function ReportBug({ path, finding }: { path: string; finding: Finding }) {
  const project = useProject();
  const [bug, setBug] = useState<BugSummary>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (bug) {
    return (
      <Link
        href={`${project.path}/bugs/${bug.id}`}
        className="py-2 text-sm font-medium text-primary underline underline-offset-4"
      >
        Open BUG-{bug.number}
      </Link>
    );
  }
  if (!project.canEdit) return null;
  return (
    <div className="grid justify-items-end gap-2">
      <Button
        size="sm"
        variant="outline"
        busy={busy}
        aria-label={`Write a bug report for ${finding.title}`}
        onClick={async () => {
          setBusy(true);
          setError("");
          try {
            setBug(await api<BugSummary>(`${project.path}/assessments/${path}/findings/${finding.key}/bug`, "POST"));
          } catch (e) {
            setError(messageOf(e));
          }
          setBusy(false);
        }}
      >
        {!busy && <Bug />} Write a bug report
      </Button>
      <FormError>{error}</FormError>
    </div>
  );
}
