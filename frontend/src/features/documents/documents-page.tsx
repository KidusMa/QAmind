"use client";

import { ClipboardPaste, FileCode2, FileText, RotateCcw, Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { useProject } from "@/components/layout/project-frame";
import { DocumentArt } from "@/components/shared/art";
import { Confirm } from "@/components/shared/confirm";
import { FormDialog } from "@/components/shared/form-dialog";
import { Page, PageHeader } from "@/components/shared/page";
import { Badge, LiveDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DataTable, type Column } from "@/components/ui/data-table";
import { Field, FormError, Input, SearchInput, Textarea } from "@/components/ui/field";
import { optionsOf, Select } from "@/components/ui/select";
import { TableSkeleton } from "@/components/ui/skeleton";
import { Empty, LoadError, StaleNote } from "@/components/ui/states";
import { toast } from "@/components/ui/toast";
import { Tooltip } from "@/components/ui/tooltip";
import { api, isActive, KINDS, messageOf, useApi, type Doc, type Kind, type Options } from "@/lib/api";
import { ago, cn, fileSize, plural, when } from "@/lib/utils";

export function DocumentsPage() {
  const project = useProject();
  const path = `${project.path}/documents`;
  const { data: documents, error, mutate } = useApi<Doc[]>(path, {
    refreshInterval: (latest) => (latest?.some((d) => isActive(d.status)) ? 1500 : 0),
  });
  const [search, setSearch] = useState("");
  const [kind, setKind] = useState("all");

  const words = search.trim().toLowerCase();
  const shown = documents?.filter(
    (d) => (kind === "all" || d.kind === kind) && d.title.toLowerCase().includes(words),
  );

  const columns: Column<Doc>[] = [
    {
      id: "title",
      header: "Title",
      sort: (d) => d.title.toLowerCase(),
      cell: (d) => (
        <div className="flex items-start gap-3">
          <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-muted text-muted-foreground max-sm:hidden">
            {d.kind === "api_spec" ? <FileCode2 aria-hidden className="size-4.5" /> : <FileText aria-hidden className="size-4.5" />}
          </span>
          <div className="min-w-0">
            {d.status === "ready" ? (
              <Link href={`${path}/${d.id}`} className="font-medium break-words hover:text-primary hover:underline">
                {d.title}
              </Link>
            ) : (
              <span className="font-medium break-words">{d.title}</span>
            )}
            <p className="text-muted-foreground">
              <span className="md:hidden">{KINDS[d.kind]}, </span>
              {fileSize(d.size)}
              {d.part_count > 0 && `, split into ${plural(d.part_count, "part")}`}
            </p>
            {d.status === "failed" && <p className="text-destructive">{d.error}</p>}
          </div>
        </div>
      ),
    },
    {
      id: "kind",
      header: "Type",
      sort: (d) => KINDS[d.kind],
      className: "max-md:hidden whitespace-nowrap text-muted-foreground",
      cell: (d) => KINDS[d.kind],
    },
    {
      id: "status",
      header: "Status",
      cell: (d) =>
        isActive(d.status) ? (
          <span role="status">
            <Badge>
              <LiveDot /> Reading
            </Badge>
          </span>
        ) : d.status === "failed" ? (
          <Badge tone="bad">Failed</Badge>
        ) : (
          <Badge tone="good">Ready</Badge>
        ),
    },
    {
      id: "added",
      header: "Added",
      sort: (d) => d.created_at,
      className: "max-md:hidden whitespace-nowrap text-muted-foreground",
      cell: (d) => (
        <time dateTime={d.created_at} title={when(d.created_at)}>
          {ago(d.created_at)}
        </time>
      ),
    },
  ];

  return (
    <Page>
      <PageHeader title="Documents" description="What your product should do. The agents read these before they judge or test anything." />
      {project.canEdit && <AddDocuments path={path} onAdded={() => mutate()} />}
      {!documents && (error ? <LoadError error={error} /> : <TableSkeleton rows={3} />)}
      {documents && <StaleNote error={error} />}
      {documents?.length === 0 && (
        <Empty art={<DocumentArt />} title="No documents yet">
          {project.canEdit
            ? "Start with a requirements document. QAMind marks what is unclear, missing or risky, right in the text."
            : "Nobody has added a document yet."}
        </Empty>
      )}
      {!!documents?.length && (
        <>
          {documents.length > 5 && (
            <div className="mb-4 grid gap-3 sm:grid-cols-[1fr_14rem]">
              <SearchInput aria-label="Search documents" placeholder="Search by title" value={search} onChange={(e) => setSearch(e.target.value)} />
              <Select aria-label="Type" value={kind} onChange={setKind} options={[{ value: "all", label: "All types" }, ...optionsOf(KINDS)]} />
            </div>
          )}
          {shown?.length === 0 ? (
            <p className="text-muted-foreground">No document matches these filters.</p>
          ) : (
            <DataTable
              label="Documents"
              rows={shown ?? []}
              columns={columns}
              actions={
                project.canEdit
                  ? (d) => (
                      <>
                        {d.status === "failed" && (
                          <Tooltip text="Try again">
                            <Button
                              variant="ghost"
                              size="icon-sm"
                              aria-label={`Process ${d.title} again`}
                              onClick={() =>
                                api(`${path}/${d.id}/retry`, "POST")
                                  .catch((e) => toast.error(messageOf(e)))
                                  .finally(() => mutate())
                              }
                            >
                              <RotateCcw />
                            </Button>
                          </Tooltip>
                        )}
                        <Confirm
                          trigger={
                            <Button variant="ghost" size="icon-sm" aria-label={`Delete ${d.title}`}>
                              <Trash2 />
                            </Button>
                          }
                          title={`Delete “${d.title}”?`}
                          description="This also deletes its analyses and removes it from the knowledge base. It can't be undone."
                          action="Delete document"
                          done="Document deleted"
                          onConfirm={async () => {
                            await api(`${path}/${d.id}`, "DELETE");
                            await mutate();
                          }}
                        />
                      </>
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

function AddDocuments({ path, onAdded }: { path: string; onAdded: () => void }) {
  const picker = useRef<HTMLInputElement>(null);
  const limit = useApi<Options>("/auth/options").data?.max_upload_mb;
  const [kind, setKind] = useState<Kind>("requirements");
  const [over, setOver] = useState(false);
  const [sending, setSending] = useState<{ name: string; at: number; of: number } | null>(null);
  const [errors, setErrors] = useState<string[]>([]);

  async function send(files: File[]) {
    setErrors([]);
    let added = 0;
    for (const [n, file] of files.entries()) {
      setSending({ name: file.name, at: n + 1, of: files.length });
      if (limit && file.size > limit * 1024 * 1024) {
        setErrors((all) => [...all, `${file.name}: This file is larger than ${limit} MB.`]);
        continue;
      }
      const form = new FormData();
      form.set("file", file);
      form.set("kind", kind);
      try {
        await api(path, "POST", form);
        added++;
      } catch (e) {
        setErrors((all) => [...all, `${file.name}: ${messageOf(e)}`]);
      }
      onAdded();
    }
    setSending(null);
    if (added) toast.success(`${plural(added, "document")} added`);
  }

  return (
    <section
      aria-label="Add documents"
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(false);
      }}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        if (!sending) send([...e.dataTransfer.files]);
      }}
      className={cn(
        "mb-6 rounded-xl border border-dashed border-input/70 bg-card/60 p-5 transition-[background-color,border-color,transform] duration-200",
        over && "scale-[1.01] border-primary bg-primary-soft",
      )}
    >
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-52 max-sm:w-full">
          <Field label="Type of document">
            {(id) => <Select id={id} value={kind} onChange={(v) => setKind(v as Kind)} options={optionsOf(KINDS)} />}
          </Field>
        </div>
        <Button busy={!!sending} onClick={() => picker.current?.click()}>
          {!sending && <Upload />} {sending ? "Uploading…" : "Choose files"}
        </Button>
        <PasteText path={path} kind={kind} onAdded={onAdded} />
        <input
          ref={picker}
          type="file"
          multiple
          hidden
          accept=".pdf,.docx,.txt,.md,.markdown,.json,.yaml,.yml"
          onChange={(e) => {
            send([...(e.target.files ?? [])]); // a copy: clearing the input empties the list
            e.target.value = "";
          }}
        />
      </div>
      <p role="status" className="mt-3 text-sm text-muted-foreground">
        {over
          ? "Drop them here."
          : sending
            ? `Uploading ${sending.name}, ${sending.at} of ${sending.of}`
            : `Or drop files here. PDF, Word, Markdown, text, or an API description in JSON or YAML${limit ? `, up to ${limit} MB` : ""}.`}
      </p>
      {errors.length > 0 && (
        <div className="mt-3 grid gap-2">
          {errors.map((message) => (
            <FormError key={message}>{message}</FormError>
          ))}
        </div>
      )}
    </section>
  );
}

function PasteText({ path, kind, onAdded }: { path: string; kind: Kind; onAdded: () => void }) {
  return (
    <FormDialog
      wide
      trigger={
        <Button variant="outline">
          <ClipboardPaste /> Paste text
        </Button>
      }
      title="Paste text"
      description="For a user story from Jira, a Confluence page or an email."
      action="Add document"
      done="Document added"
      onSubmit={async (form) => {
        await api(`${path}/text`, "POST", Object.fromEntries(form));
        onAdded();
      }}
    >
      <Field label="Title">{(id) => <Input id={id} name="title" required maxLength={200} />}</Field>
      <Field label="Type of document">
        {(id) => <Select id={id} name="kind" defaultValue={kind} options={optionsOf(KINDS)} />}
      </Field>
      <Field label="Text">{(id) => <Textarea id={id} name="text" rows={10} required />}</Field>
    </FormDialog>
  );
}
