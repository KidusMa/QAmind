"use client";

import { KeyRound, Settings2, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Confirm } from "@/components/confirm";
import { FormDialog } from "@/components/form-dialog";
import { Counts, RUN_STATUS } from "@/components/outcome";
import { useProject } from "@/components/project-frame";
import { Button } from "@/components/ui/button";
import { Field, FormError, Input } from "@/components/ui/field";
import { api, isActive, messageOf, useApi, type Run, type TestEnvironment } from "@/lib/api";
import { when } from "@/lib/utils";

export default function RunsPage() {
  const project = useProject();
  const path = `${project.path}/runs`;
  const { data: runs, error, mutate } = useApi<Run[]>(path, {
    refreshInterval: (latest) => (latest?.some((r) => isActive(r.status)) ? 2000 : 0),
  });

  return (
    <main className="mx-auto w-full max-w-5xl px-4 py-8 sm:px-6">
      <h1 className="text-2xl font-semibold tracking-tight">Runs</h1>
      <Environment />
      <h2 className="mt-10 text-lg font-semibold">Test runs</h2>
      <FormError>{error?.message}</FormError>
      {runs?.length === 0 && (
        <p className="mt-2 text-muted-foreground">
          Nothing has run yet. Choose tests on the{" "}
          <Link href={`${project.path}/tests`} className="text-primary underline underline-offset-4">
            Tests page
          </Link>{" "}
          and run them.
        </p>
      )}
      {!!runs?.length && (
        <ul className="mt-3 divide-y rounded-lg border bg-card">
          {runs.map((r) => (
            <li key={r.id} className="flex items-center gap-3 px-5 py-3">
              <div className="min-w-0 flex-1">
                <Link href={`${path}/${r.id}`} className="font-medium text-primary hover:underline">
                  Run {r.number}
                </Link>
                <p className="text-sm text-muted-foreground">
                  {when(r.created_at)}, {RUN_STATUS[r.status]}
                </p>
              </div>
              <Counts counts={r.counts} />
              {project.canEdit && !isActive(r.status) && (
                <Confirm
                  trigger={
                    <Button variant="ghost" size="icon" aria-label={`Delete run ${r.number}`}>
                      <Trash2 />
                    </Button>
                  }
                  title={`Delete run ${r.number}?`}
                  description="This also deletes its screenshots and videos. It can't be undone."
                  action="Delete run"
                  onConfirm={async () => {
                    await api(`${path}/${r.id}`, "DELETE");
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

function Environment() {
  const project = useProject();
  const path = `${project.path}/test-environment`;
  const { data: environment, mutate } = useApi<TestEnvironment>(path);
  const [error, setError] = useState("");
  if (!environment) return null;

  async function forget(name: string) {
    setError("");
    try {
      await api(`${path}/variables/${name}`, "DELETE");
    } catch (e) {
      setError(messageOf(e));
    }
    await mutate();
  }

  return (
    <section className="mt-6 rounded-lg border bg-card p-5">
      <h2 className="text-lg font-semibold">Where tests run</h2>
      <dl className="mt-3 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[8rem_1fr]">
        <dt className="text-muted-foreground">Application</dt>
        <dd className="break-all">{environment.app_url ?? "Not set"}</dd>
        <dt className="text-muted-foreground">API</dt>
        <dd className="break-all">{environment.api_url ?? "Not set"}</dd>
        <dt className="text-muted-foreground">Variables</dt>
        <dd>
          {environment.variables.length === 0 && "None"}
          <ul className="flex flex-wrap gap-2">
            {environment.variables.map((name) => (
              <li key={name} className="inline-flex items-center gap-1 rounded-md bg-muted px-2 py-0.5 font-mono">
                {name}
                {project.isOwner && (
                  <button
                    aria-label={`Delete the variable ${name}`}
                    className="grid size-6 place-items-center rounded hover:bg-card"
                    onClick={() => forget(name)}
                  >
                    <X className="size-3.5" />
                  </button>
                )}
              </li>
            ))}
          </ul>
        </dd>
      </dl>
      <FormError>{error}</FormError>
      {project.isOwner ? (
        <div className="mt-4 flex flex-wrap gap-2">
          <FormDialog
            trigger={
              <Button variant="outline">
                <Settings2 /> Set addresses
              </Button>
            }
            title="Set addresses"
            description="Use a test environment, not the application that customers use. An address on this computer, such as http://localhost:8080, works too."
            action="Save"
            onSubmit={async (form) => {
              await api(path, "PUT", { app_url: form.get("app_url"), api_url: form.get("api_url") });
              await mutate();
            }}
          >
            <Field label="Application" hint="Where browser tests start.">
              {(id) => (
                <Input
                  id={id}
                  name="app_url"
                  type="url"
                  defaultValue={environment.app_url ?? ""}
                  placeholder="https://test.example.com"
                />
              )}
            </Field>
            <Field label="API" hint="Where API tests send their requests.">
              {(id) => (
                <Input
                  id={id}
                  name="api_url"
                  type="url"
                  defaultValue={environment.api_url ?? ""}
                  placeholder="https://test.example.com/api"
                />
              )}
            </Field>
          </FormDialog>
          <FormDialog
            trigger={
              <Button variant="outline">
                <KeyRound /> Set a variable
              </Button>
            }
            title="Set a variable"
            description="For passwords and tokens of test accounts. Values are stored encrypted, and nobody can read them here again."
            action="Save"
            onSubmit={async (form) => {
              const name = String(form.get("name"));
              await api(`${path}/variables/${encodeURIComponent(name)}`, "PUT", { value: form.get("value") });
              await mutate();
            }}
          >
            <Field label="Name" hint="Tests refer to it as {{name}}.">
              {(id) => (
                <Input
                  id={id}
                  name="name"
                  required
                  maxLength={100}
                  pattern="[A-Za-z_][A-Za-z0-9_\-]*"
                  title="Letters, digits, - and _"
                  autoComplete="off"
                  placeholder="token"
                />
              )}
            </Field>
            <Field label="Value">
              {(id) => <Input id={id} name="value" type="password" required autoComplete="off" />}
            </Field>
          </FormDialog>
        </div>
      ) : (
        <p className="mt-4 text-sm text-muted-foreground">An owner of this project can change this.</p>
      )}
    </section>
  );
}
