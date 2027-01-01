"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useSWRConfig } from "swr";
import { useProject } from "@/components/layout/project-frame";
import { Initials } from "@/components/layout/sidebar";
import { Confirm } from "@/components/shared/confirm";
import { Page, PageHeader } from "@/components/shared/page";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field, FormError, Input, Textarea } from "@/components/ui/field";
import { Select, type Option } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toast";
import { api, messageOf, useApi, type Member } from "@/lib/api";
import { cn } from "@/lib/utils";
import { ActiveTestingSettings, QualityGateSettings } from "./gate-settings";
import { PipelineSettings, ReleaseSettings } from "./pipeline-settings";

const ROLES: Option[] = [
  { value: "viewer", label: "Viewer", hint: "Reads documents and analyses" },
  { value: "editor", label: "Editor", hint: "Adds documents, runs analyses" },
  { value: "owner", label: "Owner", hint: "Also manages people and settings" },
];
const PARTS = [
  ["details", "Details"],
  ["people", "People"],
  ["release", "Release"],
  ["gates", "Quality gates"],
  ["active-testing", "Load and security tests"],
  ["pipelines", "Build pipelines"],
  ["delete", "Delete project"],
];

export function SettingsPage() {
  const project = useProject();
  const router = useRouter();
  if (!project.isOwner) return <Page className="text-muted-foreground">Only owners can change project settings.</Page>;
  return (
    <Page>
      <PageHeader title="Settings" />
      <div className="grid gap-8 lg:grid-cols-[11rem_minmax(0,1fr)]">
        <PartNav />
        <div className="grid max-w-3xl gap-6">
          <Details />
          <People />
          <ReleaseSettings />
          <QualityGateSettings />
          <ActiveTestingSettings />
          <PipelineSettings />
          <Card id="delete" className="border-destructive/40 p-6">
            <CardHeader
              title="Delete project"
              description="Deletes every document, design, test, run, bug and knowledge base entry in this project."
            />
            <div className="mt-4">
              <Confirm
                trigger={<Button variant="destructive">Delete project</Button>}
                title={`Delete “${project.name}”?`}
                description="Everyone in the project loses its documents, designs, tests and bugs. This can't be undone."
                action="Delete project"
                done="Project deleted"
                onConfirm={async () => {
                  await api(project.path, "DELETE");
                  router.replace("/");
                }}
              />
            </div>
          </Card>
        </div>
      </div>
    </Page>
  );
}

/** Links to the parts of the page. The one on screen is marked. */
function PartNav() {
  const [current, setCurrent] = useState(PARTS[0][0]);
  useEffect(() => {
    const observer = new IntersectionObserver(
      (entries) => {
        const seen = entries.find((e) => e.isIntersecting);
        if (seen) setCurrent(seen.target.id);
      },
      { rootMargin: "-20% 0px -70% 0px" },
    );
    const watch = () => {
      for (const [id] of PARTS) {
        const part = document.getElementById(id);
        if (part) observer.observe(part);
      }
    };
    watch();
    const later = setTimeout(watch, 1000); // some parts appear once their data is there
    return () => {
      clearTimeout(later);
      observer.disconnect();
    };
  }, []);
  return (
    <nav aria-label="Settings" className="max-lg:hidden">
      <ul className="sticky top-22 grid gap-0.5 border-l text-sm">
        {PARTS.map(([id, label]) => (
          <li key={id}>
            <a
              href={`#${id}`}
              aria-current={current === id ? "location" : undefined}
              className={cn(
                "-ml-px block border-l-2 border-transparent py-1.5 pl-4 text-muted-foreground transition-colors hover:text-foreground",
                current === id && "border-primary font-medium text-foreground",
              )}
            >
              {label}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}

function Details() {
  const project = useProject();
  const { mutate } = useSWRConfig();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      const saved = await api(project.path, "PATCH", Object.fromEntries(new FormData(event.currentTarget)));
      await Promise.all([mutate(project.path, saved, { revalidate: false }), mutate("/projects")]);
      toast.success("Details saved");
    } catch (e) {
      setError(messageOf(e));
    }
    setBusy(false);
  }

  return (
    <form onSubmit={submit}>
      <Card id="details" className="grid gap-5 p-6">
        <CardHeader title="Details" />
        <Field label="Name">
          {(id) => <Input id={id} name="name" defaultValue={project.name} required maxLength={200} />}
        </Field>
        <Field label="Description">
          {(id) => <Textarea id={id} name="description" defaultValue={project.description} rows={3} maxLength={2000} />}
        </Field>
        <FormError>{error}</FormError>
        <Button busy={busy} className="justify-self-start">
          Save details
        </Button>
      </Card>
    </form>
  );
}

function People() {
  const project = useProject();
  const path = `${project.path}/members`;
  const { mutate: refresh } = useSWRConfig();
  const { data: members, mutate } = useApi<Member[]>(path);
  const [error, setError] = useState("");

  async function change(action: Promise<unknown>, done: string) {
    setError("");
    try {
      await action;
      toast.success(done);
    } catch (e) {
      setError(messageOf(e));
    }
    await Promise.all([mutate(), refresh(project.path)]);
  }

  return (
    <Card id="people" className="grid gap-5 p-6">
      <CardHeader title="People" description="Everyone here can see all of this project." />
      {!members && <Skeleton className="h-16 rounded-lg" />}
      <ul className="divide-y">
        {members?.map(({ user, role }) => (
          <li key={user.id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0">
            <span className="flex min-w-0 items-center gap-3">
              <Initials name={user.name} round className="size-9" />
              <span className="min-w-0 text-sm">
                <span className="font-medium">{user.name}</span>
                <span className="block break-all text-muted-foreground">{user.email}</span>
              </span>
            </span>
            <span className="flex items-center gap-2">
              <Select
                aria-label={`Role of ${user.name}`}
                className="w-32"
                value={role}
                onChange={(next) => change(api(`${path}/${user.id}`, "PATCH", { role: next }), `${user.name} is now ${next}`)}
                options={ROLES}
              />
              <Confirm
                trigger={
                  <Button variant="ghost" size="sm">
                    Remove
                  </Button>
                }
                title={`Remove ${user.name}?`}
                description="They lose access to this project right away. You can add them again later."
                action="Remove"
                done={`${user.name} removed`}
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
        className="grid items-end gap-3 border-t pt-5 sm:grid-cols-[1fr_10rem_auto]"
        onSubmit={(e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const values = Object.fromEntries(new FormData(form));
          change(
            api(path, "POST", values).then(() => form.reset()),
            `${values.email} added`,
          );
        }}
      >
        <Field label="Add someone by email">
          {(id) => <Input id={id} name="email" type="email" required placeholder="name@company.com" />}
        </Field>
        <Field label="Role">{(id) => <Select id={id} name="role" defaultValue="editor" options={ROLES} />}</Field>
        <Button variant="outline">Add person</Button>
      </form>
      <FormError>{error}</FormError>
    </Card>
  );
}
