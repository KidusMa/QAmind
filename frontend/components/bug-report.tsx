"use client";

import { ExternalLink, FileDown, Pencil, Send, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, messageOf, useApi, type Bug, type BugStatus, type Match, type Tracker } from "@/lib/api";
import { when } from "@/lib/utils";
import { BugDialog } from "./bug-dialog";
import { BUG_STATUS, SeverityLabel } from "./bug-labels";
import { Confirm } from "./confirm";
import { FormDialog } from "./form-dialog";
import { Judge } from "./judge";
import { useProject } from "./project-frame";
import { Button } from "./ui/button";
import { FormError, Select } from "./ui/field";

export function BugReport({ bugId }: { bugId: string }) {
  const project = useProject();
  const router = useRouter();
  const list = `${project.path}/bugs`;
  const path = `${list}/${bugId}`;
  const { data: bug, error, mutate } = useApi<Bug>(path);
  const { data: tracker } = useApi<Tracker | null>(`${project.path}/tracker`);
  const [message, setMessage] = useState("");
  const [note, setNote] = useState("");
  if (!bug) {
    return (
      <p className="p-8 text-muted-foreground" role="status">
        {error ? error.message : "Loading…"}
      </p>
    );
  }

  async function setStatus(status: BugStatus) {
    setMessage("");
    try {
      await mutate(await api<Bug>(`${path}/status`, "PUT", { status }), { revalidate: false });
    } catch (e) {
      setMessage(messageOf(e));
    }
  }

  const best = bug.matches?.[0];
  return (
    <main className="mx-auto w-full max-w-5xl px-4 py-8 sm:px-6">
      <p className="text-sm text-muted-foreground">
        <Link href={list} className="text-primary hover:underline">
          Bugs
        </Link>{" "}
        / BUG-{bug.number}
      </p>
      <h1 className="mt-1 text-2xl font-semibold tracking-tight break-words">{bug.title}</h1>
      <p className="mt-1 text-sm text-muted-foreground">
        <SeverityLabel severity={bug.severity} />, {bug.priority} priority, added {when(bug.created_at)}
        {bug.engine && ` by ${bug.engine === "rules" ? "fixed rules" : bug.engine}`}
      </p>
      <div className="mt-4 flex flex-wrap items-center gap-2">
        {project.canEdit && (
          <>
            <Select
              aria-label="Status"
              className="w-40"
              value={bug.status}
              onChange={(e) => setStatus(e.target.value as BugStatus)}
            >
              {Object.entries(BUG_STATUS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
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

      <div className="mt-6 grid gap-8 lg:grid-cols-[1fr_20rem]">
        <div className="grid content-start gap-6">
          <Part title="Environment">{bug.environment}</Part>
          {bug.steps.length > 0 && (
            <section>
              <h2 className="font-semibold">Steps to reproduce</h2>
              <ol className="mt-1 list-decimal pl-5">
                {bug.steps.map((step, n) => (
                  <li key={n} className="break-words">
                    {step}
                  </li>
                ))}
              </ol>
            </section>
          )}
          <Part title="Expected result">{bug.expected}</Part>
          <Part title="Actual result">{bug.actual}</Part>
          <Part title="Probable cause">{bug.root_cause}</Part>
          {bug.root_cause && bug.confidence !== null && (
            <p className="-mt-5 text-sm text-muted-foreground">{bug.confidence}% sure. This is an estimate.</p>
          )}
          <Part title="Suggested fix">{bug.suggested_fix}</Part>
          {bug.files.includes("screenshot.png") && (
            <figure>
              <figcaption className="mb-1 font-semibold">Screenshot</figcaption>
              <a href={`/api${path}/files/screenshot.png`} target="_blank" rel="noreferrer">
                {/* eslint-disable-next-line @next/next/no-img-element -- served by the API, behind the session cookie */}
                <img
                  src={`/api${path}/files/screenshot.png`}
                  alt="Screenshot of the page when the test failed"
                  className="w-full rounded-md border"
                />
              </a>
            </figure>
          )}
          {bug.files.includes("video.webm") && (
            <figure>
              <figcaption className="mb-1 font-semibold">Video</figcaption>
              <video
                controls
                muted
                preload="metadata"
                src={`/api${path}/files/video.webm`}
                className="w-full rounded-md border"
              />
            </figure>
          )}
          {bug.logs && (
            <section>
              <h2 className="font-semibold">Logs</h2>
              <pre className="mt-1 max-h-96 overflow-auto rounded-md bg-muted p-3 font-mono text-xs leading-relaxed break-words whitespace-pre-wrap">
                {bug.logs}
              </pre>
            </section>
          )}
        </div>
        <aside className="grid content-start gap-6">
          <Duplicates bug={bug} path={path} onChecked={(b) => mutate(b, { revalidate: false })} />
          {(bug.tests.length > 0 || bug.last_run_number) && (
            <section className="text-sm">
              <h2 className="text-base font-semibold">Found by</h2>
              <ul className="mt-1 grid gap-1">
                {bug.tests.map((t) => (
                  <li key={t} className="break-words">
                    {t}
                  </li>
                ))}
              </ul>
              {bug.last_run_number && (
                <p className="mt-2 text-muted-foreground">
                  Seen in {bug.occurrences === 1 ? "1 run" : `${bug.occurrences} runs`}, last in{" "}
                  {bug.last_run_id ? (
                    <Link
                      href={`${project.path}/runs/${bug.last_run_id}`}
                      className="text-primary underline underline-offset-4"
                    >
                      run {bug.last_run_number}
                    </Link>
                  ) : (
                    `run ${bug.last_run_number}`
                  )}
                  .
                </p>
              )}
            </section>
          )}
        </aside>
      </div>
    </main>
  );
}

function Part({ title, children }: { title: string; children: string }) {
  if (!children) return null;
  return (
    <section>
      <h2 className="font-semibold">{title}</h2>
      <p className="mt-1 max-w-prose break-words whitespace-pre-line">{children}</p>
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
    <section className="text-sm" aria-label="Possible duplicates">
      <h2 className="text-base font-semibold">Possible duplicates</h2>
      {bug.matches === null && <p className="mt-1 text-muted-foreground">Not checked yet.</p>}
      {bug.matches?.length === 0 && <p className="mt-1 text-muted-foreground">None found.</p>}
      <ul className="divide-y">
        {bug.matches?.map((m) => (
          <li key={m.id} className="py-3">
            <p>
              <span className="font-semibold tabular-nums">{m.probability}%</span>{" "}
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
        <Button variant="outline" size="sm" className="mt-2" onClick={check} disabled={busy}>
          {busy ? "Comparing…" : bug.matches === null ? "Check for duplicates" : "Check again"}
        </Button>
      )}
    </section>
  );
}
