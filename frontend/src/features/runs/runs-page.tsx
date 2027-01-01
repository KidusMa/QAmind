"use client";

import { KeyRound, Settings2, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { OutcomeBar } from "@/components/charts/small";
import { useProject } from "@/components/layout/project-frame";
import { RunArt } from "@/components/shared/art";
import { Confirm } from "@/components/shared/confirm";
import { FormDialog } from "@/components/shared/form-dialog";
import { Page, PageHeader } from "@/components/shared/page";
import { LiveDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { DataTable, type Column } from "@/components/ui/data-table";
import { DateRangePicker, inRange, type DateRange } from "@/components/ui/date-range";
import { Field, FormError, Input } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { Skeleton, TableSkeleton } from "@/components/ui/skeleton";
import { Empty, LoadError, StaleNote } from "@/components/ui/states";
import { api, isActive, messageOf, useApi, type Run, type TestEnvironment } from "@/lib/api";
import { ago, percent, when } from "@/lib/utils";
import { Counts, RUN_STATUS } from "./outcome";

const FILTERS: Record<string, { label: string; test: (run: Run) => boolean }> = {
  all: { label: "Every result", test: () => true },
  problems: { label: "With failures", test: (r) => !!r.counts.failed || !!r.counts.blocked },
  clean: { label: "Everything passed", test: (r) => r.status === "done" && !r.counts.failed && !r.counts.blocked },
};
const rateOf = (r: Run) => {
  const { passed = 0, failed = 0, blocked = 0 } = r.counts;
  return percent(passed, passed + failed + blocked);
};

export function RunsPage() {
  const project = useProject();
  const path = `${project.path}/runs`;
  const { data: runs, error, mutate } = useApi<Run[]>(path, {
    refreshInterval: (latest) => (latest?.some((r) => isActive(r.status)) ? 2000 : 0),
  });
  const [filter, setFilter] = useState("all");
  const [range, setRange] = useState<DateRange>();
  const shown = runs?.filter((r) => FILTERS[filter].test(r) && inRange(r.created_at, range));

  const columns: Column<Run>[] = [
    {
      id: "number",
      header: "Run",
      sort: (r) => r.number,
      cell: (r) => (
        <>
          <span className="flex items-center gap-2">
            <Link href={`${path}/${r.id}`} className="font-medium whitespace-nowrap hover:text-primary hover:underline">
              Run {r.number}
            </Link>
            {isActive(r.status) && <LiveDot />}
          </span>
          <p className="text-muted-foreground">
            <time dateTime={r.created_at} title={when(r.created_at)}>
              {ago(r.created_at)}
            </time>
            , {RUN_STATUS[r.status]}
            {r.pipeline && `, by the pipeline ${r.pipeline}`}
          </p>
        </>
      ),
    },
    {
      id: "result",
      header: "Result",
      className: "min-w-40 sm:min-w-64",
      cell: (r) => (
        <span className="grid gap-1.5 pt-1.5">
          <OutcomeBar counts={r.counts} />
          <Counts counts={r.counts} className="text-muted-foreground" />
        </span>
      ),
    },
    {
      id: "rate",
      header: "Passed",
      className: "max-md:hidden text-right",
      sort: rateOf,
      cell: (r) => (isActive(r.status) ? "" : `${rateOf(r)}%`),
    },
  ];

  return (
    <Page>
      <PageHeader title="Runs" description="Every time tests ran, and what came out." />
      <Environment />
      {!runs && (error ? <LoadError error={error} /> : <TableSkeleton />)}
      {runs && <StaleNote error={error} />}
      {runs?.length === 0 && (
        <Empty
          art={<RunArt />}
          title="Nothing has run yet"
          action={
            <Button asChild>
              <Link href={`${project.path}/tests`}>Choose tests to run</Link>
            </Button>
          }
        >
          QAMind runs browser and API tests against the addresses above, and keeps the screenshots and videos.
        </Empty>
      )}
      {!!runs?.length && (
        <>
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-lg font-semibold tracking-tight">Test runs</h2>
            <div className="flex flex-wrap gap-3">
              <Select
                aria-label="Result"
                className="w-44"
                value={filter}
                onChange={setFilter}
                options={Object.entries(FILTERS).map(([value, f]) => ({ value, label: f.label }))}
              />
              <DateRangePicker value={range} onChange={setRange} />
            </div>
          </div>
          {shown?.length === 0 ? (
            <p className="text-muted-foreground">No run matches these filters.</p>
          ) : (
            <DataTable
              label="Test runs"
              rows={shown ?? []}
              columns={columns}
              actions={
                project.canEdit
                  ? (r) =>
                      !isActive(r.status) && (
                        <Confirm
                          trigger={
                            <Button variant="ghost" size="icon-sm" aria-label={`Delete run ${r.number}`}>
                              <Trash2 />
                            </Button>
                          }
                          title={`Delete run ${r.number}?`}
                          description="This also deletes its screenshots and videos. It can't be undone."
                          action="Delete run"
                          done={`Run ${r.number} deleted`}
                          onConfirm={async () => {
                            await api(`${path}/${r.id}`, "DELETE");
                            await mutate();
                          }}
                        />
                      )
                  : undefined
              }
            />
          )}
        </>
      )}
    </Page>
  );
}

function Environment() {
  const project = useProject();
  const path = `${project.path}/test-environment`;
  const { data: environment, mutate } = useApi<TestEnvironment>(path);
  const [error, setError] = useState("");
  if (!environment) return <Skeleton className="mb-8 h-44 rounded-xl" />;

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
    <Card className="mb-8 p-5">
      <CardHeader title="Where tests run" />
      <dl className="mt-4 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[8rem_1fr]">
        <dt className="text-muted-foreground">Application</dt>
        <dd className="break-all">{environment.app_url ?? <span className="text-muted-foreground">Not set</span>}</dd>
        <dt className="text-muted-foreground">API</dt>
        <dd className="break-all">{environment.api_url ?? <span className="text-muted-foreground">Not set</span>}</dd>
        <dt className="text-muted-foreground">Variables</dt>
        <dd>
          {environment.variables.length === 0 && <span className="text-muted-foreground">None</span>}
          <ul className="flex flex-wrap gap-2">
            {environment.variables.map((name) => (
              <li key={name} className="inline-flex items-center gap-1 rounded-md bg-muted py-0.5 pr-1 pl-2 font-mono text-xs">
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
            done="Addresses saved"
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
            done="Variable saved"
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
    </Card>
  );
}
