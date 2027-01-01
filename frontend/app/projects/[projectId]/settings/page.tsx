"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useSWRConfig } from "swr";
import { Confirm } from "@/components/confirm";
import { PipelineSettings, ReleaseSettings } from "@/components/pipeline-settings";
import { useProject } from "@/components/project-frame";
import { Button } from "@/components/ui/button";
import { Field, FormError, Input, Select, Textarea } from "@/components/ui/field";
import { api, messageOf, useApi, type Member, type Role } from "@/lib/api";

const ROLES: Record<Role, string> = {
  viewer: "Viewer: reads documents and analyses",
  editor: "Editor: adds documents, runs analyses",
  owner: "Owner: also manages people and settings",
};
const RoleOptions = () => Object.entries(ROLES).map(([value, label]) => <option key={value} value={value}>{label}</option>);

export default function SettingsPage() {
  const project = useProject();
  const router = useRouter();
  if (!project.isOwner) return <p className="p-8 text-muted-foreground">Only owners can change project settings.</p>;
  return (
    <main className="mx-auto grid w-full max-w-3xl gap-10 px-4 py-8 sm:px-6">
      <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
      <Details />
      <People />
      <ReleaseSettings />
      <PipelineSettings />
      <section>
        <h2 className="text-lg font-semibold">Delete project</h2>
        <p className="mt-1 mb-3 text-sm text-muted-foreground">
          Deletes every document, design, analysis and knowledge base entry in this project.
        </p>
        <Confirm
          trigger={<Button variant="destructive">Delete project</Button>}
          title={`Delete “${project.name}”?`}
          description="Everyone in the project loses its documents, designs and analyses. This can't be undone."
          action="Delete project"
          onConfirm={async () => {
            await api(project.path, "DELETE");
            router.replace("/");
          }}
        />
      </section>
    </main>
  );
}

function Details() {
  const project = useProject();
  const { mutate } = useSWRConfig();
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSaved(false);
    try {
      await mutate(
        project.path,
        await api(project.path, "PATCH", Object.fromEntries(new FormData(event.currentTarget))),
        { revalidate: false },
      );
      setSaved(true);
    } catch (e) {
      setError(messageOf(e));
    }
  }

  return (
    <form onSubmit={submit} onChange={() => setSaved(false)} className="grid gap-4">
      <h2 className="text-lg font-semibold">Details</h2>
      <Field label="Name">
        {(id) => <Input id={id} name="name" defaultValue={project.name} required maxLength={200} />}
      </Field>
      <Field label="Description">
        {(id) => <Textarea id={id} name="description" defaultValue={project.description} rows={3} maxLength={2000} />}
      </Field>
      <FormError>{error}</FormError>
      <div className="flex items-center gap-3">
        <Button>Save details</Button>
        <span role="status" className="text-sm text-muted-foreground">
          {saved && "Details saved"}
        </span>
      </div>
    </form>
  );
}

function People() {
  const project = useProject();
  const path = `${project.path}/members`;
  const { mutate: refresh } = useSWRConfig();
  const { data: members, mutate } = useApi<Member[]>(path);
  const [error, setError] = useState("");

  async function change(action: Promise<unknown>) {
    setError("");
    try {
      await action;
    } catch (e) {
      setError(messageOf(e));
    }
    await Promise.all([mutate(), refresh(project.path)]);
  }

  return (
    <section className="grid gap-4">
      <h2 className="text-lg font-semibold">People</h2>
      <ul className="divide-y rounded-lg border bg-card">
        {members?.map(({ user, role }) => (
          <li key={user.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3">
            <span className="min-w-0">
              <span className="font-medium">{user.name}</span>
              <span className="block text-sm break-all text-muted-foreground">{user.email}</span>
            </span>
            <span className="flex max-w-full items-center gap-2">
              <Select
                aria-label={`Role of ${user.name}`}
                className="w-auto min-w-0 flex-1"
                value={role}
                onChange={(e) => change(api(`${path}/${user.id}`, "PATCH", { role: e.target.value }))}
              >
                <RoleOptions />
              </Select>
              <Confirm
                trigger={
                  <Button variant="ghost" size="sm">
                    Remove
                  </Button>
                }
                title={`Remove ${user.name}?`}
                description="They lose access to this project right away. You can add them again later."
                action="Remove"
                onConfirm={async () => {
                  await api(`${path}/${user.id}`, "DELETE");
                  await Promise.all([mutate(), refresh(project.path)]);
                }}
              />
            </span>
          </li>
        ))}
      </ul>
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          const form = e.currentTarget;
          change(api(path, "POST", Object.fromEntries(new FormData(form))).then(() => form.reset()));
        }}
      >
        <div className="min-w-52 flex-1">
          <Field label="Add someone by email">
            {(id) => <Input id={id} name="email" type="email" required placeholder="name@company.com" />}
          </Field>
        </div>
        <div className="min-w-52 flex-1">
          <Field label="Role">
            {(id) => (
              <Select id={id} name="role" defaultValue="editor">
                <RoleOptions />
              </Select>
            )}
          </Field>
        </div>
        <Button variant="outline">Add person</Button>
      </form>
      <FormError>{error}</FormError>
    </section>
  );
}
