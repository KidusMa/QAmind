"use client";

import { GitCompare, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useProject } from "@/components/layout/project-frame";
import { ChangeArt } from "@/components/shared/art";
import { Confirm } from "@/components/shared/confirm";
import { FormDialog } from "@/components/shared/form-dialog";
import { Page, PageHeader } from "@/components/shared/page";
import { Badge, LiveDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DataTable, type Column } from "@/components/ui/data-table";
import { Field, Input, SearchInput, Textarea } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { TableSkeleton } from "@/components/ui/skeleton";
import { Empty, LoadError, StaleNote } from "@/components/ui/states";
import { api, isActive, useApi, type Change, type ChangeSummary } from "@/lib/api";
import { ago, plural, when } from "@/lib/utils";
import { RiskLabel } from "./risk";

export function ChangesPage() {
  const project = useProject();
  const path = `${project.path}/changes`;
  const { data: changes, error, mutate } = useApi<ChangeSummary[]>(path, {
    refreshInterval: (latest) => (latest?.some((c) => isActive(c.status)) ? 1500 : 0),
  });
  const [search, setSearch] = useState("");
  const words = search.trim().toLowerCase();
  const shown = changes?.filter((c) => `change ${c.number} ${c.title} ${c.pipeline ?? ""}`.toLowerCase().includes(words));

  const columns: Column<ChangeSummary>[] = [
    {
      id: "title",
      header: "Change",
      sort: (c) => c.number,
      cell: (c) => (
        <>
          <Link href={`${path}/${c.id}`} className="font-medium break-words hover:text-primary hover:underline">
            {c.title}
          </Link>
          <p className="mt-0.5 text-muted-foreground">
            Change {c.number}
            {c.pipeline && `, from the pipeline ${c.pipeline}`}
          </p>
        </>
      ),
    },
    {
      id: "risk",
      header: "Risk",
      sort: (c) => c.risk ?? -1,
      cell: (c) =>
        c.risk !== null && c.level ? (
          <RiskLabel score={c.risk} level={c.level} />
        ) : c.status === "failed" ? (
          <Badge tone="bad">Failed</Badge>
        ) : (
          <Badge>
            <LiveDot /> Planning
          </Badge>
        ),
    },
    {
      id: "chosen",
      header: "Recommended",
      className: "max-md:hidden whitespace-nowrap text-muted-foreground",
      sort: (c) => c.chosen ?? -1,
      cell: (c) => c.chosen !== null && plural(c.chosen, "test"),
    },
    {
      id: "added",
      header: "Added",
      className: "max-md:hidden whitespace-nowrap text-muted-foreground",
      sort: (c) => c.created_at,
      cell: (c) => (
        <time dateTime={c.created_at} title={when(c.created_at)}>
          {ago(c.created_at)}
        </time>
      ),
    },
  ];

  return (
    <Page>
      <PageHeader
        title="Regression"
        description="Give QAMind a code change. It works out what the change can break, how risky it is, and which tests to run first."
      >
        {project.canEdit && !!changes?.length && <AddChange path={path} />}
      </PageHeader>
      {!changes && (error ? <LoadError error={error} /> : <TableSkeleton />)}
      {changes && <StaleNote error={error} />}
      {changes?.length === 0 && (
        <Empty art={<ChangeArt />} title="No changes yet" action={project.canEdit && <AddChange path={path} />}>
          Add a pull request or a diff. A build pipeline can add them too
          {project.isOwner && (
            <>
              , with a key from{" "}
              <Link href={`${project.path}/settings#pipelines`} className="text-primary underline underline-offset-4">
                Settings
              </Link>
            </>
          )}
          .
        </Empty>
      )}
      {!!changes?.length && (
        <>
          {changes.length > 5 && (
            <SearchInput
              className="mb-4"
              aria-label="Search changes"
              placeholder="Search by title or number"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          )}
          {shown?.length === 0 ? (
            <p className="text-muted-foreground">No change matches “{search.trim()}”.</p>
          ) : (
            <DataTable
              label="Changes"
              rows={shown ?? []}
              columns={columns}
              actions={
                project.canEdit
                  ? (c) => (
                      <Confirm
                        trigger={
                          <Button variant="ghost" size="icon-sm" aria-label={`Delete change ${c.number}`}>
                            <Trash2 />
                          </Button>
                        }
                        title={`Delete change ${c.number}?`}
                        description="Its test runs stay, but QAMind forgets which files made tests fail in them. This can't be undone."
                        action="Delete change"
                        done={`Change ${c.number} deleted`}
                        onConfirm={async () => {
                          await api(`${path}/${c.id}`, "DELETE");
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
          <Select
            id={id}
            value={from}
            onChange={setFrom}
            options={[
              { value: "github", label: "GitHub" },
              { value: "diff", label: "A diff, from any Git server or your computer" },
            ]}
          />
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
            {(id) => <Input id={id} name="file" type="file" accept=".diff,.patch,.txt" className="h-auto py-1.5" />}
          </Field>
        </>
      )}
    </FormDialog>
  );
}
