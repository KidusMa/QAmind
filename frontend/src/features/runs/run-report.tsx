"use client";

import { FileDown, Square } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { api, CATEGORIES, isActive, messageOf, useApi, type Result, type ResultSummary, type Run } from "@/lib/api";
import { useTitle } from "@/lib/hooks";
import { cn, percent, when } from "@/lib/utils";
import { OutcomeBar, Ring } from "@/components/charts/small";
import { useProject } from "@/components/layout/project-frame";
import { Page, PageHeader } from "@/components/shared/page";
import { LiveDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { CountUp } from "@/components/ui/count-up";
import { Details } from "@/components/ui/details";
import { Checkbox, FormError, SearchInput } from "@/components/ui/field";
import { DetailSkeleton, Loading, Skeleton } from "@/components/ui/skeleton";
import { LoadError } from "@/components/ui/states";
import { Investigation } from "./investigation";
import { Counts, OutcomeLabel, RUN_STATUS } from "./outcome";

const seconds = (ms: number) => (ms < 100 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);

export function RunReport({ runId }: { runId: string }) {
  const project = useProject();
  const path = `${project.path}/runs/${runId}`;
  const { data: run, error, mutate } = useApi<Run>(path, {
    refreshInterval: (latest) => (isActive(latest?.status) ? 1000 : 0),
    onSuccess: () => reload(),
  });
  const { data: results, error: resultsError, mutate: reload } = useApi<ResultSummary[]>(`${path}/results`);
  const [onlyProblems, setOnlyProblems] = useState(false);
  const [stopError, setStopError] = useState("");
  const [search, setSearch] = useState("");
  useTitle(run && `Run ${run.number}`);
  // The results come from a second request. Wait for both, so that nothing jumps.
  if (!run || !results) {
    const failed = error ?? resultsError;
    return failed ? <LoadError error={failed} className="mx-auto my-16 w-full max-w-lg" /> : <DetailSkeleton />;
  }

  const active = isActive(run.status);
  const total = results.length;
  const done = total - (run.counts.waiting ?? 0) - (run.counts.running ?? 0);
  const words = search.trim().toLowerCase();
  const shown = results.filter(
    (r) =>
      (!onlyProblems || r.outcome === "failed" || r.outcome === "blocked") &&
      `tc-${r.number} ${r.title}`.toLowerCase().includes(words),
  );
  const { passed = 0, failed = 0, blocked = 0 } = run.counts;
  const rate = percent(passed, passed + failed + blocked);
  const time = results.reduce((sum, r) => sum + (r.duration_ms ?? 0), 0);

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
    <Page>
      <PageHeader
        title={`Run ${run.number}`}
        description={
          <span className="text-sm">
            {when(run.created_at)}, {RUN_STATUS[run.status]}
            {run.pipeline && `, started by the pipeline ${run.pipeline}`}
            {run.change_id && (
              <>
                {", "}
                <Link href={`${project.path}/changes/${run.change_id}`} className="text-primary underline underline-offset-4">
                  for this change
                </Link>
              </>
            )}
          </span>
        }
      >
        {active && project.canEdit && (
          <Button variant="outline" onClick={stop}>
            <Square /> Stop
          </Button>
        )}
        {!active && (
          <Button variant="outline" asChild>
            <a href={`/api${path}/report.html`}>
              <FileDown /> Export report (HTML)
            </a>
          </Button>
        )}
      </PageHeader>
      <FormError>{stopError || run.error}</FormError>
      <Card aria-label="Result" className="flex flex-wrap items-center gap-x-8 gap-y-5 p-5">
        <Ring
          value={active ? percent(done, total) : rate}
          tone={failed ? "bad" : blocked ? "warning" : "good"}
          size={108}
          label={active ? `${done} of ${total} finished` : `${rate}% passed`}
        >
          <p className="text-2xl font-semibold tracking-tight">
            <CountUp value={active ? percent(done, total) : rate} suffix="%" />
          </p>
          <p className="text-xs text-muted-foreground">{active ? "done" : "passed"}</p>
        </Ring>
        <div className="min-w-60 flex-1">
          {active ? (
            <p role="status" className="flex items-start gap-2.5 text-sm">
              <LiveDot className="mt-1.5" />
              {run.status === "queued"
                ? "Waiting for the test runner. If this takes longer than a minute, check that its container is up: docker compose ps runner"
                : `${done} of ${total} finished. You can leave this page.`}
            </p>
          ) : (
            total > 0 && (
              <p className="text-sm text-muted-foreground">
                {total} tests, {seconds(time)} of testing
              </p>
            )
          )}
          <OutcomeBar counts={run.counts} className="mt-3 h-2.5" />
          <Counts counts={run.counts} className="mt-3 gap-x-5 gap-y-1" />
        </div>
      </Card>
      {!active && (
        <Investigation
          runId={runId}
          anythingFailed={!!results.some((r) => r.outcome === "failed" || r.outcome === "blocked" || r.attempts > 1)}
        />
      )}
      <div className="mt-8 mb-3 flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <h2 className="text-lg font-semibold tracking-tight">Results</h2>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
          <label className="flex cursor-pointer items-center gap-2.5 text-sm">
            <Checkbox checked={onlyProblems} onChange={(e) => setOnlyProblems(e.target.checked)} />
            Show only failed and blocked tests
          </label>
          <SearchInput
            aria-label="Search results"
            placeholder="Search"
            className="w-56 max-sm:w-full"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
      </div>
      {shown?.length === 0 && (
        <p className="text-muted-foreground">{words ? "No result matches this search." : "No test failed or was blocked."}</p>
      )}
      {!!shown?.length && (
        <ul className="divide-y overflow-clip rounded-xl border bg-card shadow-card">
          {shown.map((r) => (
            <ResultRow key={r.id} path={`${path}/results/${r.id}`} result={r} />
          ))}
        </ul>
      )}
    </Page>
  );
}

function ResultRow({ path, result }: { path: string; result: ResultSummary }) {
  const [open, setOpen] = useState(false);
  const finished = result.outcome !== "waiting" && result.outcome !== "running";
  return (
    <li>
      <Details
        onToggle={(e) => setOpen(e.currentTarget.open)}
        summaryClassName="rounded-none px-5 py-3 font-normal hover:bg-muted/50 hover:text-foreground"
        summary={
          <>
            <span className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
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
          </>
        }
      >
        <div className="px-5 pb-5 sm:pl-11">
          {open && finished && <Detail path={path} />}
          {open && !finished && <p className="text-sm text-muted-foreground">Details follow when it has finished.</p>}
        </div>
      </Details>
    </li>
  );
}

function Detail({ path }: { path: string }) {
  const { data, error } = useApi<Result>(path, { revalidateOnFocus: false });
  if (!data) {
    return error ? (
      <FormError>{error.message}</FormError>
    ) : (
      <Loading className="grid gap-2">
        <Skeleton className="h-3 w-2/3" />
        <Skeleton className="h-3 w-1/2" />
        <Skeleton className="h-24" />
      </Loading>
    );
  }
  const { steps, console: messages = [], network = [], request, response, statuses } = data.detail;
  return (
    <div className="grid animate-fade gap-5 text-sm">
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
              <span className="text-muted-foreground">{s.ms !== undefined && seconds(s.ms)}</span>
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
                  className="w-full rounded-lg border"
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
                className="w-full rounded-lg border"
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
    <Details open={!closed} summary={title}>
      <pre
        tabIndex={0}
        className="mt-2 max-h-80 overflow-auto rounded-lg border bg-muted/60 p-4 font-mono text-xs leading-relaxed break-words whitespace-pre-wrap"
      >
        {children}
      </pre>
    </Details>
  );
}
