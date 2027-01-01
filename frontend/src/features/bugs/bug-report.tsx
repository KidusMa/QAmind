"use client";

import { ExternalLink, FileDown, Pencil, Send, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, messageOf, useApi, type Bug, type BugStatus, type Match, type Tracker } from "@/lib/api";
import { useTitle } from "@/lib/hooks";
import { when } from "@/lib/utils";
import { useProject } from "@/components/layout/project-frame";
import { Confirm } from "@/components/shared/confirm";
import { FormDialog } from "@/components/shared/form-dialog";
import { Judge } from "@/components/shared/judge";
import { Page, PageHeader } from "@/components/shared/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { FormError } from "@/components/ui/field";
import { Progress } from "@/components/ui/progress";
import { optionsOf, Select } from "@/components/ui/select";
import { DetailSkeleton } from "@/components/ui/skeleton";
import { LoadError } from "@/components/ui/states";
import { toast } from "@/components/ui/toast";
import { Tooltip } from "@/components/ui/tooltip";
import { BugDialog } from "./bug-dialog";
import { BUG_STATUS, SeverityLabel, StatusBadge } from "./bug-labels";

export function BugReport({ bugId }: { bugId: string }) {
  const project = useProject();
  const router = useRouter();
  const list = `${project.path}/bugs`;
  const path = `${list}/${bugId}`;
  const { data: bug, error, mutate } = useApi<Bug>(path);
  const { data: tracker } = useApi<Tracker | null>(`${project.path}/tracker`);
  const [message, setMessage] = useState("");
  const [note, setNote] = useState("");
  useTitle(bug && `BUG-${bug.number}: ${bug.title}`);
  if (!bug) {
    return error ? <LoadError error={error} className="mx-auto my-16 w-full max-w-lg" /> : <DetailSkeleton />;
  }

  async function setStatus(status: BugStatus) {
    setMessage("");
    try {
      await mutate(await api<Bug>(`${path}/status`, "PUT", { status }), { revalidate: false });
      toast.success(`Status changed to ${BUG_STATUS[status].toLowerCase()}`);
    } catch (e) {
      setMessage(messageOf(e));
    }
  }

  const best = bug.matches?.[0];
  return (
    <Page>
      <PageHeader
        title={bug.title}
        description={
          <span className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-sm">
            <span className="font-mono text-xs">BUG-{bug.number}</span>
            <StatusBadge status={bug.status} />
            <SeverityLabel severity={bug.severity} />
            <span>
              <span className="capitalize">{bug.priority}</span> priority, added {when(bug.created_at)}
              {bug.engine && ` by ${bug.engine === "rules" ? "fixed rules" : bug.engine}`}
            </span>
          </span>
        }
      />
      <div className="flex flex-wrap items-center gap-2">
        {project.canEdit && (
          <>
            <Select
              aria-label="Status"
              className="w-40"
              value={bug.status}
              onChange={(status) => setStatus(status as BugStatus)}
              options={optionsOf(BUG_STATUS)}
            />
            <BugDialog
              key={JSON.stringify(bug)}
              path={list}
              bug={bug}
              onSaved={(saved) => mutate(saved, { revalidate: false })}
              trigger={
                <Button variant="outline">
                  <Pencil /> Edit
                </Button>
              }
            />
          </>
        )}
        <Button variant="outline" asChild>
          <a href={`/api${path}/export.md`}>
            <FileDown /> Export
          </a>
        </Button>
        {bug.external_key ? (
          <Button variant="outline" asChild>
            <a href={bug.external_url ?? undefined} target="_blank" rel="noreferrer">
              <ExternalLink /> Open {bug.external_key}
            </a>
          </Button>
        ) : (
          project.canEdit &&
          tracker && (
            <FormDialog
              trigger={
                <Button>
                  <Send /> Send to {tracker.name}
                </Button>
              }
              title={`Send to ${tracker.name}?`}
              description={`This creates an issue in ${tracker.place} with this report, its logs and its files. Everyone who can see that project can read it.`}
              action="Create issue"
              onSubmit={async () => {
                const sent = await api<{ bug: Bug; note: string | null }>(`${path}/send`, "POST");
                setNote(sent.note ?? "");
                await mutate(sent.bug, { revalidate: false });
              }}
            >
              {best && best.probability >= 50 && (
                <p className="text-sm text-medium">
                  {best.key} may be the same bug ({best.probability}%). Look at it first.
                </p>
              )}
            </FormDialog>
          )
        )}
        {project.canEdit && (
          <Confirm
            trigger={
              <Button variant="ghost" size="icon" aria-label="Delete bug">
                <Trash2 />
              </Button>
            }
            title={`Delete BUG-${bug.number}?`}
            description="If the same test fails again, it is reported again. To prevent that, set the status to Not a bug instead."
            action="Delete bug"
            done={`BUG-${bug.number} deleted`}
            onConfirm={async () => {
              await api(path, "DELETE");
              router.push(list);
            }}
          />
        )}
      </div>
      <FormError>{message}</FormError>
      {note && (
        <p role="status" className="mt-2 text-sm">
          {note}
        </p>
      )}

      <div className="mt-6 grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_21rem]">
        <div className="grid min-w-0 gap-5">
          <Card className="grid gap-6 p-6">
            <Part title="Environment">{bug.environment}</Part>
            {bug.steps.length > 0 && (
              <section>
                <h2 className="font-semibold tracking-tight">Steps to reproduce</h2>
                <ol className="mt-3 grid gap-2.5 text-sm">
                  {bug.steps.map((step, n) => (
                    <li key={n} className="flex gap-3">
                      <span
                        aria-hidden
                        className="grid size-6 shrink-0 place-items-center rounded-full bg-muted text-xs font-medium"
                      >
                        {n + 1}
                      </span>
                      <span className="min-w-0 pt-0.5 break-words">{step}</span>
                    </li>
                  ))}
                </ol>
              </section>
            )}
            {(bug.expected || bug.actual) && (
              <div className="grid gap-6 border-t pt-6 sm:grid-cols-2">
                <Part title="Expected result">{bug.expected}</Part>
                <Part title="Actual result">{bug.actual}</Part>
              </div>
            )}
            {!bug.environment && !bug.steps.length && !bug.expected && !bug.actual && (
              <p className="text-sm text-muted-foreground">
                Nothing is written down yet.{project.canEdit && " Choose Edit to add steps and what happened."}
              </p>
            )}
          </Card>
          {(bug.root_cause || bug.suggested_fix) && (
            <Card className="grid gap-6 p-6">
              <div>
                <Part title="Probable cause">{bug.root_cause}</Part>
                {bug.root_cause && bug.confidence !== null && (
                  <p className="mt-3 flex items-center gap-3 text-sm text-muted-foreground">
                    <Progress value={bug.confidence} className="w-24" />
                    <span>
                      <Tooltip text="The agent’s own estimate, not a measurement.">
                        <Badge tabIndex={0}>{bug.confidence}% sure</Badge>
                      </Tooltip>
                    </span>
                  </p>
                )}
              </div>
              <Part title="Suggested fix">{bug.suggested_fix}</Part>
            </Card>
          )}
          {bug.files.length > 0 && (
            <Card className="grid gap-6 p-6">
              {bug.files.includes("screenshot.png") && (
                <figure>
                  <figcaption className="mb-2 font-semibold tracking-tight">Screenshot</figcaption>
                  <a href={`/api${path}/files/screenshot.png`} target="_blank" rel="noreferrer">
                    {/* eslint-disable-next-line @next/next/no-img-element -- served by the API, behind the session cookie */}
                    <img
                      src={`/api${path}/files/screenshot.png`}
                      alt="Screenshot of the page when the test failed"
                      className="w-full rounded-lg border transition-shadow hover:shadow-lift"
                    />
                  </a>
                </figure>
              )}
              {bug.files.includes("video.webm") && (
                <figure>
                  <figcaption className="mb-2 font-semibold tracking-tight">Video</figcaption>
                  <video
                    controls
                    muted
                    preload="metadata"
                    src={`/api${path}/files/video.webm`}
                    className="w-full rounded-lg border"
                  />
                </figure>
              )}
            </Card>
          )}
          {bug.logs && (
            <Card className="p-6">
              <CardHeader title="Logs" />
              <pre
                tabIndex={0}
                className="mt-3 max-h-96 overflow-auto rounded-lg border bg-muted/60 p-4 font-mono text-xs leading-relaxed break-words whitespace-pre-wrap"
              >
                {bug.logs}
              </pre>
            </Card>
          )}
        </div>
        <div className="grid gap-5 lg:sticky lg:top-20">
          <Duplicates bug={bug} path={path} onChecked={(b) => mutate(b, { revalidate: false })} />
          {(bug.tests.length > 0 || bug.last_run_number) && (
            <Card className="p-5 text-sm">
              <CardHeader title="Found by" />
              <ul className="mt-2 grid gap-1.5">
                {bug.tests.map((t) => (
                  <li key={t} className="break-words">
                    {t}
                  </li>
                ))}
              </ul>
              {bug.last_run_number && (
                <p className="mt-3 text-muted-foreground">
                  Seen in {bug.occurrences === 1 ? "1 run" : `${bug.occurrences} runs`}, last in{" "}
                  {bug.last_run_id ? (
                    <Link href={`${project.path}/runs/${bug.last_run_id}`} className="text-primary underline underline-offset-4">
                      run {bug.last_run_number}
                    </Link>
                  ) : (
                    `run ${bug.last_run_number}`
                  )}
                  .
                </p>
              )}
            </Card>
          )}
        </div>
      </div>
    </Page>
  );
}

function Part({ title, children }: { title: string; children: string }) {
  if (!children) return null;
  return (
    <section>
      <h2 className="font-semibold tracking-tight">{title}</h2>
      <p className="mt-1.5 max-w-prose text-sm leading-6 break-words whitespace-pre-line">{children}</p>
    </section>
  );
}

function advice(match: Match): string {
  if (match.probability >= 80) return "Probably the same bug. Add what is new there instead of reporting it again.";
  if (match.probability >= 50) return "May be the same bug. Compare them before you send this one.";
  return "Related, but probably a different bug.";
}

function Duplicates({ bug, path, onChecked }: { bug: Bug; path: string; onChecked: (bug: Bug) => void }) {
  const project = useProject();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function check() {
    setBusy(true);
    setError("");
    try {
      onChecked(await api<Bug>(`${path}/duplicates`, "POST"));
    } catch (e) {
      setError(messageOf(e));
    }
    setBusy(false);
  }

  return (
    <Card className="p-5 text-sm" aria-label="Possible duplicates">
      <CardHeader title="Possible duplicates" />
      {bug.matches === null && <p className="mt-1 text-muted-foreground">Not checked yet.</p>}
      {bug.matches?.length === 0 && <p className="mt-1 text-muted-foreground">None found.</p>}
      <ul className="divide-y">
        {bug.matches?.map((m) => (
          <li key={m.id} className="py-3">
            <Progress value={m.probability} className="mb-2" />
            <p>
              <span className="font-semibold">{m.probability}%</span>{" "}
              {m.kind === "bug" ? (
                <Link href={`${project.path}/bugs/${m.id}`} className="text-primary underline underline-offset-4">
                  {m.key}
                </Link>
              ) : (
                <a
                  href={m.url ?? undefined}
                  target="_blank"
                  rel="noreferrer"
                  className="text-primary underline underline-offset-4"
                >
                  {m.key}
                </a>
              )}
              <span className="text-muted-foreground">, {m.state.toLowerCase()}</span>
            </p>
            <p className="break-words">{m.title}</p>
            <p className="mt-1 text-muted-foreground">
              {m.reason} {advice(m)}
            </p>
            <Judge
              agent="duplicates"
              subject={`“${bug.title}” is the same bug as “${m.title}”`}
              question="Is it the same bug?"
              answers={["Same bug", "Different bug"]}
            />
          </li>
        ))}
      </ul>
      <FormError>{error}</FormError>
      {project.canEdit && (
        <Button variant="outline" size="sm" className="mt-3" onClick={check} busy={busy}>
          {busy ? "Comparing…" : bug.matches === null ? "Check for duplicates" : "Check again"}
        </Button>
      )}
    </Card>
  );
}
