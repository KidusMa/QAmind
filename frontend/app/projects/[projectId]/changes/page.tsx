"use client";

import { GitCompare, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Confirm } from "@/components/confirm";
import { FormDialog } from "@/components/form-dialog";
import { useProject } from "@/components/project-frame";
import { RiskLabel } from "@/components/risk";
import { Button } from "@/components/ui/button";
import { Field, FormError, Input, Select, Textarea } from "@/components/ui/field";
import { api, isActive, useApi, type Change, type ChangeSummary } from "@/lib/api";
import { plural, when } from "@/lib/utils";

export default function ChangesPage() {
  const project = useProject();
  const path = `${project.path}/changes`;
  const { data: changes, error, mutate } = useApi<ChangeSummary[]>(path, {
    refreshInterval: (latest) => (latest?.some((c) => isActive(c.status)) ? 1500 : 0),
  });

  return (
    <main className="mx-auto w-full max-w-5xl px-4 py-8 sm:px-6">
      <h1 className="text-2xl font-semibold tracking-tight">Regression</h1>
      <p className="mt-1 max-w-prose text-muted-foreground">
        Give QAMind a code change. It works out what the change can break, how risky it is, and which tests to run first.
      </p>
      {project.canEdit && (
        <div className="mt-6">
          <AddChange path={path} />
        </div>
      )}
      <FormError>{error?.message}</FormError>
      {changes?.length === 0 && (
        <p className="mt-6 text-muted-foreground">
          No changes yet. A build pipeline can add them too
          {project.isOwner && (
            <>
              , with a key from{" "}
              <Link href={`${project.path}/settings`} className="text-primary underline underline-offset-4">
                Settings
              </Link>
            </>
          )}
          .
        </p>
      )}
      {!!changes?.length && (
        <ul className="mt-6 divide-y rounded-lg border bg-card">
          {changes.map((c) => (
            <li key={c.id} className="flex items-center gap-3 px-5 py-3">
              <div className="min-w-0 flex-1">
                <Link href={`${path}/${c.id}`} className="font-medium break-words text-primary hover:underline">
                  {c.title}
                </Link>
                <p className="text-sm text-muted-foreground">
                  Change {c.number}, {when(c.created_at)}
                  {c.pipeline && `, from the pipeline ${c.pipeline}`}
                  {c.chosen !== null && `, ${plural(c.chosen, "test")} recommended`}
                </p>
              </div>
              {c.risk !== null && c.level ? (
                <RiskLabel score={c.risk} level={c.level} />
              ) : (
                <span className="text-sm text-muted-foreground">{c.status === "failed" ? "Failed" : "Looking…"}</span>
              )}
              {project.canEdit && (
                <Confirm
                  trigger={
                    <Button variant="ghost" size="icon" aria-label={`Delete change ${c.number}`}>
                      <Trash2 />
                    </Button>
                  }
                  title={`Delete change ${c.number}?`}
                  description="Its test runs stay, but QAMind forgets which files made tests fail in them. This can't be undone."
                  action="Delete change"
                  onConfirm={async () => {
                    await api(`${path}/${c.id}`, "DELETE");
                    await mutate();
                  }}
                />
              )}
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}

function AddChange({ path }: { path: string }) {
  const router = useRouter();
  const [from, setFrom] = useState("github");

  async function submit(form: FormData) {
    const body: Record<string, string> = { title: String(form.get("title") ?? "") };
    if (from === "github") {
      body.url = String(form.get("url"));
    } else {
      const file = form.get("file");
      body.diff = file instanceof File && file.size ? await file.text() : String(form.get("diff"));
      if (!body.diff.trim()) throw new Error("Paste a diff or choose a file.");
    }
    const change = await api<Change>(path, "POST", body);
    router.push(`${path}/${change.id}`);
  }

  return (
    <FormDialog
      trigger={
        <Button>
          <GitCompare /> Add a change
        </Button>
      }
      title="Add a change"
      description="The changed lines go to the AI model, if one is set up. Files that usually hold passwords, such as .env, are left out."
      action="Plan the tests"
      onSubmit={submit}
      wide
    >
      <Field label="Where it comes from">
        {(id) => (
          <Select id={id} value={from} onChange={(e) => setFrom(e.target.value)}>
            <option value="github">GitHub</option>
            <option value="diff">A diff, from any Git server or your computer</option>
          </Select>
        )}
      </Field>
      {from === "github" ? (
        <Field
          label="Address"
          hint="Of a pull request, a commit or a comparison. For a private repository, connect it under Bugs first."
        >
          {(id) => (
            <Input
              id={id}
              name="url"
              type="url"
              required
              maxLength={1000}
              placeholder="https://github.com/owner/repository/pull/12"
            />
          )}
        </Field>
      ) : (
        <>
          <Field label="Title">{(id) => <Input id={id} name="title" maxLength={300} placeholder="Raise the limit" />}</Field>
          <Field label="Diff" hint="What this command prints: git diff main...your-branch">
            {(id) => <Textarea id={id} name="diff" rows={8} className="font-mono text-xs sm:text-xs" />}
          </Field>
          <Field label="Or a file with the diff">
            {(id) => <input id={id} name="file" type="file" accept=".diff,.patch,.txt" className="text-sm" />}
          </Field>
        </>
      )}
    </FormDialog>
  );
}
