"use client";

import { FileDown, Square } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { api, CATEGORIES, isActive, messageOf, useApi, type Result, type ResultSummary, type Run } from "@/lib/api";
import { cn, when } from "@/lib/utils";
import { Counts, OutcomeLabel, RUN_STATUS } from "./outcome";
import { Investigation } from "./investigation";
import { useProject } from "./project-frame";
import { Button } from "./ui/button";
import { FormError } from "./ui/field";

const seconds = (ms: number) => (ms < 100 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);

export function RunReport({ runId }: { runId: string }) {
  const project = useProject();
  const path = `${project.path}/runs/${runId}`;
  const { data: run, error, mutate } = useApi<Run>(path, {
    refreshInterval: (latest) => (isActive(latest?.status) ? 1000 : 0),
    onSuccess: () => reload(),
  });
  const { data: results, mutate: reload } = useApi<ResultSummary[]>(`${path}/results`);
  const [onlyProblems, setOnlyProblems] = useState(false);
  const [stopError, setStopError] = useState("");
  if (!run) {
    return (
      <p className="p-8 text-muted-foreground" role="status">
        {error ? error.message : "Loading…"}
      </p>
    );
  }

  const active = isActive(run.status);
  const total = results?.length ?? 0;
  const done = total - (run.counts.waiting ?? 0) - (run.counts.running ?? 0);
  const shown = results?.filter((r) => !onlyProblems || r.outcome === "failed" || r.outcome === "blocked");

  async function stop() {
    setStopError("");
    try {
      await api(`${path}/cancel`, "POST");
    } catch (e) {
      setStopError(messageOf(e));
    }
    await mutate();
  }

  return (
    <main className="mx-auto w-full max-w-5xl px-4 py-8 sm:px-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Run {run.number}</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {when(run.created_at)}, {RUN_STATUS[run.status]}
            {run.pipeline && `, started by the pipeline ${run.pipeline}`}
            {run.change_id && (
              <>
                {", "}
                <Link
                  href={`${project.path}/changes/${run.change_id}`}
                  className="text-primary underline underline-offset-4"
                >
                  for this change
                </Link>
              </>
            )}
          </p>
          <p className="mt-2">
            <Counts counts={run.counts} />
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {active && project.canEdit && (
            <Button variant="outline" onClick={stop}>
              <Square /> Stop
            </Button>
          )}
          {!active && (
            <Button variant="outline" asChild>
              <a href={`/api${path}/junit.xml`}>
                <FileDown /> Export report (JUnit)
              </a>
            </Button>
          )}
        </div>
      </div>
      <FormError>{stopError || run.error}</FormError>
      {!active && <Investigation runId={runId} anythingFailed={!!results?.some((r) => r.outcome === "failed" || r.outcome === "blocked" || r.attempts > 1)} />}
      {active && total > 0 && (
        <div className="mt-4" role="status">
          <div className="h-2 overflow-hidden rounded-full bg-muted">
            <div className="h-full bg-primary transition-[width]" style={{ width: `${(100 * done) / total}%` }} />
          </div>
          <p className="mt-2 text-sm text-muted-foreground">
            {run.status === "queued"
              ? "Waiting for the test runner. If this takes longer than a minute, check that its container is up: docker compose ps runner"
              : `${done} of ${total} finished. You can leave this page.`}
          </p>
        </div>
      )}
      <label className="mt-6 flex items-center gap-3 text-sm">
        <input
          type="checkbox"
          className="size-4 accent-primary"
          checked={onlyProblems}
          onChange={(e) => setOnlyProblems(e.target.checked)}
        />
        Show only failed and blocked tests
      </label>
      {shown?.length === 0 && <p className="mt-4 text-muted-foreground">No test failed or was blocked.</p>}
      {!!shown?.length && (
        <ul className="mt-3 divide-y rounded-lg border bg-card">
          {shown.map((r) => (
            <ResultRow key={r.id} path={`${path}/results/${r.id}`} result={r} />
          ))}
        </ul>
      )}
    </main>
  );
}

function ResultRow({ path, result }: { path: string; result: ResultSummary }) {
  const [open, setOpen] = useState(false);
  const finished = result.outcome !== "waiting" && result.outcome !== "running";
  return (
    <li className="px-5 py-3">
      <details onToggle={(e) => setOpen(e.currentTarget.open)}>
        <summary className="cursor-pointer">
          <span className="inline-flex w-[calc(100%-1.5rem)] flex-wrap items-baseline justify-between gap-x-4 align-top">
            <span className="min-w-0 flex-1 basis-60 font-medium break-words">{result.title}</span>
            <OutcomeLabel outcome={result.outcome} />
          </span>
          <span className="block text-sm text-muted-foreground">
            TC-{result.number}, {CATEGORIES[result.category].toLowerCase()}
            {result.duration_ms !== null && `, ${seconds(result.duration_ms)}`}
            {result.attempts > 1 &&
              (result.outcome === "passed" ? `, passed on attempt ${result.attempts}` : `, ${result.attempts} attempts`)}
          </span>
          {result.message && <span className="mt-1 block text-sm break-words">{result.message}</span>}
        </summary>
        {open && finished && <Detail path={path} />}
        {open && !finished && <p className="mt-3 text-sm text-muted-foreground">Details follow when it has finished.</p>}
      </details>
    </li>
  );
}

function Detail({ path }: { path: string }) {
  const { data, error } = useApi<Result>(path, { revalidateOnFocus: false });
  if (!data) return <p className="mt-3 text-sm text-muted-foreground">{error ? error.message : "Loading…"}</p>;
  const { steps, console: messages = [], network = [], request, response, statuses } = data.detail;
  return (
    <div className="mt-4 grid gap-5 text-sm">
      {steps && (
        <ol className="grid gap-1 font-mono text-xs leading-relaxed">
          {steps.map((s, n) => (
            <li key={n} className="grid grid-cols-[1.5rem_1fr_auto] gap-x-2">
              <span className="text-right text-muted-foreground">{n + 1}</span>
              <span
                className={cn(
                  "break-words",
                  s.status === "failed" && "font-semibold text-destructive",
                  s.status === "waiting" && "text-muted-foreground",
                )}
              >
                {s.line}
                {s.error && <span className="block font-sans text-sm">{s.error}</span>}
                {s.status === "waiting" && <span className="font-sans"> (not reached)</span>}
              </span>
              <span className="text-muted-foreground tabular-nums">{s.ms !== undefined && seconds(s.ms)}</span>
            </li>
          ))}
        </ol>
      )}
      {data.files.length > 0 && (
        <div className="grid gap-4 md:grid-cols-2">
          {data.files.includes("screenshot.png") && (
            <figure>
              <figcaption className="mb-1 font-medium">At the end</figcaption>
              <a href={`/api${path}/screenshot.png`} target="_blank" rel="noreferrer">
                {/* eslint-disable-next-line @next/next/no-img-element -- served by the API, behind the session cookie */}
                <img
                  src={`/api${path}/screenshot.png`}
                  alt="Screenshot of the page when the test ended"
                  className="w-full rounded-md border"
                />
              </a>
            </figure>
          )}
          {data.files.includes("video.webm") && (
            <figure>
              <figcaption className="mb-1 font-medium">Video</figcaption>
              <video
                controls
                muted
                preload="metadata"
                src={`/api${path}/video.webm`}
                className="w-full rounded-md border"
              />
            </figure>
          )}
        </div>
      )}
      {request && (
        <Block title="Request">
          {`${request.method} ${request.url}\n`}
          {Object.entries(request.headers)
            .map(([k, v]) => `${k}: ${v}\n`)
            .join("")}
          {request.body !== null && `\n${pretty(request.body)}`}
        </Block>
      )}
      {response && (
        <Block title={`Answer: status ${response.status} in ${response.ms} ms`}>{pretty(response.body)}</Block>
      )}
      {statuses && (
        <p>
          Answers:{" "}
          {Object.entries(statuses)
            .map(([status, count]) => `${count} × ${status}`)
            .join(", ")}
        </p>
      )}
      {messages.length > 0 && (
        <Block title={`Console (${messages.length})`} closed>
          {messages.map((m) => `${m.type}: ${m.text}`).join("\n")}
        </Block>
      )}
      {network.length > 0 && (
        <Block title={`Network (${network.length})`} closed>
          {network.map((n) => `${n.error ?? n.status} ${n.method} ${n.url}`).join("\n")}
        </Block>
      )}
    </div>
  );
}

function pretty(value: unknown): string {
  if (typeof value !== "string") return JSON.stringify(value, null, 2);
  try {
    return JSON.stringify(JSON.parse(value), null, 2);
  } catch {
    return value || "(empty)";
  }
}

function Block({ title, closed, children }: { title: string; closed?: boolean; children: React.ReactNode }) {
  return (
    <details open={!closed}>
      <summary className="cursor-pointer font-medium">{title}</summary>
      <pre className="mt-1 max-h-80 overflow-auto rounded-md bg-muted p-3 font-mono text-xs leading-relaxed break-words whitespace-pre-wrap">
        {children}
      </pre>
    </details>
  );
}
