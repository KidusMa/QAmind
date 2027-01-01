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
import { cn, plural } from "@/lib/utils";
import { AgentLog, AgentProgress, FAILURE_STEPS } from "./agent-steps";
import { Judge } from "./judge";
import { useProject } from "./project-frame";
import { Button } from "./ui/button";
import { FormError } from "./ui/field";

const VERDICTS: Record<FailureVerdict, { label: string; color: string }> = {
  defect: { label: "Bug in the application", color: "text-destructive" },
  test: { label: "The test is wrong", color: "text-medium" },
  environment: { label: "Settings or environment", color: "text-medium" },
  unstable: { label: "Passes only sometimes", color: "text-medium" },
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
  const { data, mutate } = useApi<Data | null>(`${path}/latest`, {
    refreshInterval: (latest) => (isActive(latest?.status) ? 1000 : 0),
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (data === undefined || (!data && !anythingFailed)) return null;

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
    <section aria-label="Why tests failed" className="mt-6 rounded-lg border bg-card p-5">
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
            <Button variant={data?.result ? "outline" : "default"} onClick={start} disabled={busy}>
              <SearchCheck /> {data ? "Investigate again" : "Investigate failures"}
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
    </section>
  );
}

function ProblemRow({ problem: p }: { problem: Problem }) {
  const project = useProject();
  const verdict = VERDICTS[p.verdict];
  return (
    <li className="py-4">
      <p className={cn("text-sm font-medium", verdict.color)}>{verdict.label}</p>
      <h3 className="font-medium break-words">{p.title}</h3>
      <p className="mt-1 max-w-prose text-sm break-words">{p.root_cause}</p>
      <p className="mt-1 max-w-prose text-sm break-words">
        <span className="font-medium">Suggested fix:</span> {p.suggested_fix}
      </p>
      <p className="mt-1 text-sm text-muted-foreground">
        {p.confidence !== null && `${p.confidence}% sure of the cause, `}
        {p.tests.map((t) => `TC-${t.number}`).join(", ")}
      </p>
      {p.evidence.length > 0 && (
        <details className="mt-1 text-sm">
          <summary className="cursor-pointer text-muted-foreground">{plural(p.evidence.length, "piece")} of evidence</summary>
          <ul className="mt-1 grid gap-1">
            {p.evidence.map((e, n) => (
              <li key={n} className="break-words">
                <span className="text-muted-foreground">{e.source}: </span>
                <q>{e.quote}</q>
              </li>
            ))}
          </ul>
        </details>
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
