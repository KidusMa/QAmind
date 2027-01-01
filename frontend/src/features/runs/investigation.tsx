"use client";

import { SearchCheck } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import {
  api,
  isActive,
  messageOf,
  useApi,
  type FailureVerdict,
  type Investigation as Data,
  type Problem,
} from "@/lib/api";
import { plural } from "@/lib/utils";
import { AgentLog, AgentProgress, FAILURE_STEPS } from "@/components/shared/agent-steps";
import { Judge } from "@/components/shared/judge";
import { useProject } from "@/components/layout/project-frame";
import { Button } from "@/components/ui/button";
import { Badge, type Tone } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Details } from "@/components/ui/details";
import { FormError } from "@/components/ui/field";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";

const VERDICTS: Record<FailureVerdict, { label: string; tone: Tone }> = {
  defect: { label: "Bug in the application", tone: "bad" },
  test: { label: "The test is wrong", tone: "warning" },
  environment: { label: "Settings or environment", tone: "warning" },
  unstable: { label: "Passes only sometimes", tone: "warning" },
};
const KNOWN = {
  open: "already reported",
  returned: "was fixed before, and is back",
  rejected: "marked as not a bug earlier",
};

/** Why the tests of a run failed. */
export function Investigation({ runId, anythingFailed }: { runId: string; anythingFailed: boolean }) {
  const project = useProject();
  const path = `${project.path}/runs/${runId}/investigations`;
  const { data, error: failed, mutate } = useApi<Data | null>(`${path}/latest`, {
    refreshInterval: (latest) => (isActive(latest?.status) ? 1000 : 0),
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!data && !anythingFailed) return null;
  if (data === undefined) return failed ? null : <Skeleton className="mt-6 h-64 rounded-xl" />;

  async function start() {
    setBusy(true);
    setError("");
    try {
      await api(path, "POST");
    } catch (e) {
      setError(messageOf(e));
    }
    await mutate();
    setBusy(false);
  }

  const running = isActive(data?.status);
  const labels = FAILURE_STEPS;
  return (
    <Card aria-label="Why tests failed" className="mt-6 p-5">
      {running && data ? (
        <AgentProgress steps={data.steps} labels={labels} title="Investigating" />
      ) : (
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">Why tests failed</h2>
            {!data?.result && (
              <p className="mt-1 max-w-prose text-sm text-muted-foreground">
                QAMind looks for the cause of each failure, writes a bug report for every real bug, and checks whether it
                was reported before.
              </p>
            )}
          </div>
          {project.canEdit && (
            <Button variant={data?.result ? "outline" : "default"} onClick={start} busy={busy}>
              {!busy && <SearchCheck />} {data ? "Investigate again" : "Investigate failures"}
            </Button>
          )}
        </div>
      )}
      <FormError>{error || data?.error}</FormError>
      {!running && data?.result && (
        <>
          <ul className="mt-3 divide-y">
            {data.result.problems.map((p, n) => (
              <ProblemRow key={n} problem={p} />
            ))}
          </ul>
          {data.result.notes.map((note) => (
            <p key={note} className="mt-3 text-sm text-muted-foreground">
              {note}
            </p>
          ))}
          <AgentLog steps={data.steps} engine={data.engine} labels={labels} />
        </>
      )}
    </Card>
  );
}

function ProblemRow({ problem: p }: { problem: Problem }) {
  const project = useProject();
  const verdict = VERDICTS[p.verdict];
  return (
    <li className="py-5 first:pt-3">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Badge tone={verdict.tone}>{verdict.label}</Badge>
        <span className="text-sm text-muted-foreground">{p.tests.map((t) => `TC-${t.number}`).join(", ")}</span>
        {p.confidence !== null && (
          <span className="flex items-center gap-2 text-sm text-muted-foreground">
            <Progress value={p.confidence} className="w-16" />
            {p.confidence}% sure of the cause
          </span>
        )}
      </div>
      <h3 className="mt-2 font-medium break-words">{p.title}</h3>
      <p className="mt-1 max-w-prose text-sm break-words">{p.root_cause}</p>
      <p className="mt-3 max-w-prose rounded-lg bg-muted px-3 py-2 text-sm break-words">
        <span className="font-medium">Suggested fix:</span> {p.suggested_fix}
      </p>
      {p.evidence.length > 0 && (
        <Details
          summary={`${plural(p.evidence.length, "piece")} of evidence`}
          className="mt-3 text-sm"
          summaryClassName="font-normal text-muted-foreground"
        >
          <ul className="mt-2 grid gap-1 pl-6">
            {p.evidence.map((e, n) => (
              <li key={n} className="break-words">
                <span className="text-muted-foreground">{e.source}: </span>
                <q>{e.quote}</q>
              </li>
            ))}
          </ul>
        </Details>
      )}
      {!p.known && <Judge agent="failures" subject={`${p.title}. Cause: ${p.root_cause}`} question="Is this right?" />}
      {p.bug_id && (
        <p className="mt-2 text-sm">
          <Link href={`${project.path}/bugs/${p.bug_id}`} className="text-primary underline underline-offset-4">
            Open BUG-{p.bug_number}
          </Link>
          {p.known && <span className="text-muted-foreground">, {KNOWN[p.known]}</span>}
        </p>
      )}
    </li>
  );
}
