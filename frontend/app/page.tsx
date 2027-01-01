"use client";

import { Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Shell } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTrigger } from "@/components/ui/dialog";
import { Field, FormError, Input, Textarea } from "@/components/ui/field";
import { api, messageOf, useApi, type Project } from "@/lib/api";
import { plural } from "@/lib/utils";

export default function ProjectsPage() {
  return (
    <Shell>
      <Projects />
    </Shell>
  );
}

function Projects() {
  const { data: projects, error } = useApi<Project[]>("/projects");
  return (
    <main className="mx-auto w-full max-w-4xl px-4 py-8 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">Projects</h1>
        {!!projects?.length && <NewProject />}
      </div>
      {error && <FormError>{error.message}</FormError>}
      {projects?.length === 0 && (
        <div className="mt-6 grid justify-items-start gap-3 rounded-lg border bg-card p-6">
          <h2 className="text-lg font-semibold">Start with a project</h2>
          <p className="max-w-prose text-muted-foreground">
            A project holds the requirements, designs and past bugs for one product. Add a requirements document to it
            and QAMind lists what is unclear, missing or risky.
          </p>
          <NewProject />
        </div>
      )}
      {!!projects?.length && (
        <ul className="mt-6 divide-y rounded-lg border bg-card">
          {projects.map((p) => (
            <li key={p.id}>
              <Link
                href={`/projects/${p.id}`}
                className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 px-5 py-4 hover:bg-muted/60"
              >
                <span className="min-w-0">
                  <span className="font-medium">{p.name}</span>
                  {p.description && <span className="block text-sm text-muted-foreground">{p.description}</span>}
                </span>
                <span className="text-sm text-muted-foreground">{plural(p.document_count, "document")}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}

function NewProject() {
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    try {
      const project = await api<Project>("/projects", "POST", Object.fromEntries(new FormData(event.currentTarget)));
      router.push(`/projects/${project.id}`);
    } catch (e) {
      setError(messageOf(e));
      setBusy(false);
    }
  }

  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button>
          <Plus /> New project
        </Button>
      </DialogTrigger>
      <DialogContent title="New project">
        <form onSubmit={submit} className="grid gap-4">
          <Field label="Name">{(id) => <Input id={id} name="name" required maxLength={200} />}</Field>
          <Field label="Description (optional)">
            {(id) => <Textarea id={id} name="description" rows={3} maxLength={2000} />}
          </Field>
          <FormError>{error}</FormError>
          <Button disabled={busy} className="justify-self-end">
            Create project
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  );
}
