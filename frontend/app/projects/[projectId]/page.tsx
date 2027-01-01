"use client";

import { ClipboardPaste, RotateCcw, Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { Confirm } from "@/components/confirm";
import { useProject } from "@/components/project-frame";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTrigger } from "@/components/ui/dialog";
import { Field, FormError, Input, Select, Textarea } from "@/components/ui/field";
import { api, isActive, KINDS, messageOf, useApi, type Doc, type Kind, type Options } from "@/lib/api";
import { cn, fileSize, when } from "@/lib/utils";

const KindOptions = () => Object.entries(KINDS).map(([value, label]) => <option key={value} value={value}>{label}</option>);

export default function DocumentsPage() {
  const project = useProject();
  const path = `${project.path}/documents`;
  const { data: documents, error, mutate } = useApi<Doc[]>(path, {
    refreshInterval: (latest) => (latest?.some((d) => isActive(d.status)) ? 1500 : 0),
  });

  async function remove(id: string) {
    await api(`${path}/${id}`, "DELETE");
    await mutate();
  }

  return (
    <main className="mx-auto w-full max-w-5xl px-4 py-8 sm:px-6">
      <h1 className="text-2xl font-semibold tracking-tight">Documents</h1>
      {project.canEdit && <AddDocuments path={path} onAdded={() => mutate()} />}
      <FormError>{error?.message}</FormError>
      {documents?.length === 0 && !project.canEdit && (
        <p className="mt-6 text-muted-foreground">Nobody has added a document yet.</p>
      )}
      {!!documents?.length && (
        <ul className="mt-6 divide-y rounded-lg border bg-card">
          {documents.map((d) => (
            <li key={d.id} className="flex items-center gap-3 px-5 py-3">
              <div className="min-w-0 flex-1">
                {d.status === "ready" ? (
                  <Link href={`${path}/${d.id}`} className="font-medium break-words text-primary hover:underline">
                    {d.title}
                  </Link>
                ) : (
                  <span className="font-medium break-words">{d.title}</span>
                )}
                <p className="text-sm text-muted-foreground">
                  {KINDS[d.kind]}, {fileSize(d.size)}, added {when(d.created_at)}
                </p>
                {d.status === "failed" && <p className="text-sm text-destructive">{d.error}</p>}
                {isActive(d.status) && (
                  <p role="status" className="text-sm">
                    Adding to the knowledge base…
                  </p>
                )}
              </div>
              {project.canEdit && d.status === "failed" && (
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={`Process ${d.title} again`}
                  onClick={() => api(`${path}/${d.id}/retry`, "POST").finally(() => mutate())}
                >
                  <RotateCcw />
                </Button>
              )}
              {project.canEdit && (
                <Confirm
                  trigger={
                    <Button variant="ghost" size="icon" aria-label={`Delete ${d.title}`}>
                      <Trash2 />
                    </Button>
                  }
                  title={`Delete “${d.title}”?`}
                  description="This also deletes its analyses and removes it from the knowledge base. It can't be undone."
                  action="Delete document"
                  onConfirm={() => remove(d.id)}
                />
              )}
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}

function AddDocuments({ path, onAdded }: { path: string; onAdded: () => void }) {
  const picker = useRef<HTMLInputElement>(null);
  const limit = useApi<Options>("/auth/options").data?.max_upload_mb;
  const [kind, setKind] = useState<Kind>("requirements");
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);

  async function send(files: File[]) {
    setBusy(true);
    setErrors([]);
    for (const file of files) {
      if (limit && file.size > limit * 1024 * 1024) {
        setErrors((all) => [...all, `${file.name}: This file is larger than ${limit} MB.`]);
        continue;
      }
      const form = new FormData();
      form.set("file", file);
      form.set("kind", kind);
      try {
        await api(path, "POST", form);
      } catch (e) {
        setErrors((all) => [...all, `${file.name}: ${messageOf(e)}`]);
      }
      onAdded();
    }
    setBusy(false);
  }

  return (
    <section
      aria-label="Add documents"
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        send([...e.dataTransfer.files]);
      }}
      className={cn("mt-6 rounded-lg border border-dashed border-input p-5", over && "border-primary bg-primary/5")}
    >
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-52">
          <Field label="Type of document">
            {(id) => (
              <Select id={id} value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
                <KindOptions />
              </Select>
            )}
          </Field>
        </div>
        <Button disabled={busy} onClick={() => picker.current?.click()}>
          <Upload /> {busy ? "Uploading…" : "Choose files"}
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
      <p className="mt-3 text-sm text-muted-foreground">Or drop files here. PDF, Word, Markdown, text, or an API description in JSON or YAML{limit ? `, up to ${limit} MB` : ""}.</p>
      {errors.map((message) => (
        <FormError key={message}>{message}</FormError>
      ))}
    </section>
  );
}

function PasteText({ path, kind, onAdded }: { path: string; kind: Kind; onAdded: () => void }) {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api(`${path}/text`, "POST", Object.fromEntries(new FormData(event.currentTarget)));
      onAdded();
      setOpen(false);
    } catch (e) {
      setError(messageOf(e));
    }
    setBusy(false);
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="outline">
          <ClipboardPaste /> Paste text
        </Button>
      </DialogTrigger>
      <DialogContent title="Paste text" description="For a user story from Jira, a Confluence page or an email.">
        <form onSubmit={submit} className="grid gap-4">
          <Field label="Title">{(id) => <Input id={id} name="title" required maxLength={200} />}</Field>
          <Field label="Type of document">
            {(id) => (
              <Select id={id} name="kind" defaultValue={kind}>
                <KindOptions />
              </Select>
            )}
          </Field>
          <Field label="Text">{(id) => <Textarea id={id} name="text" rows={10} required />}</Field>
          <FormError>{error}</FormError>
          <Button disabled={busy} className="justify-self-end">
            Add document
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  );
}
