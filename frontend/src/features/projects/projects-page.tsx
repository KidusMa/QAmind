"use client";

import { ArrowRight, Bug, FileText, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Sparkline } from "@/components/charts/small";
import { Initials } from "@/components/layout/sidebar";
import { ProjectArt } from "@/components/shared/art";
import { FormDialog } from "@/components/shared/form-dialog";
import { Page, PageHeader } from "@/components/shared/page";
import { Badge, type Tone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { interactive } from "@/components/ui/card";
import { Field, Input, SearchInput, Textarea } from "@/components/ui/field";
import { Loading, Skeleton } from "@/components/ui/skeleton";
import { Empty, LoadError, StaleNote } from "@/components/ui/states";
import { rateOf, totalOf } from "@/features/dashboard/insights";
import { api, useApi, type DashboardData, type Project, type User } from "@/lib/api";
import { cn, plural } from "@/lib/utils";

export function ProjectsPage() {
  const { data: projects, error } = useApi<Project[]>("/projects");
  const { data: user } = useApi<User>("/auth/me");
  const [search, setSearch] = useState("");
  const words = search.trim().toLowerCase();
  const shown = projects?.filter((p) => `${p.name} ${p.description}`.toLowerCase().includes(words));

  return (
    <Page>
      <PageHeader title="Projects" description={user && `Welcome back, ${user.name}.`}>
        {!!projects?.length && (
          <>
            {projects.length > 6 && (
              <SearchInput
                aria-label="Search projects"
                placeholder="Search projects"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            )}
            <NewProject />
          </>
        )}
      </PageHeader>
      {!projects && (error ? <LoadError error={error} /> : <CardsSkeleton />)}
      {projects && <StaleNote error={error} />}
      {projects?.length === 0 && (
        <Empty art={<ProjectArt />} title="Start with a project" action={<NewProject />}>
          A project holds the requirements, designs, tests and bugs of one product. Add a requirements document to it, and
          QAMind lists what is unclear, missing or risky.
        </Empty>
      )}
      {!!projects?.length && shown?.length === 0 && <p className="text-muted-foreground">No project matches “{search.trim()}”.</p>}
      {!!shown?.length && (
        <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {shown.map((p, n) => (
            <li key={p.id} className="animate-rise stagger" style={{ "--i": n } as React.CSSProperties}>
              <ProjectCard project={p} />
            </li>
          ))}
        </ul>
      )}
    </Page>
  );
}

const VERDICTS: Record<DashboardData["verdict"], { label: string; tone: Tone }> = {
  ready: { label: "Ready to release", tone: "good" },
  not_ready: { label: "Not ready", tone: "bad" },
  unknown: { label: "Not enough known", tone: "neutral" },
};

function ProjectCard({ project: p }: { project: Project }) {
  const { data } = useApi<DashboardData>(`/projects/${p.id}/dashboard`, { revalidateOnFocus: false });
  const runs = data?.runs.filter((r) => totalOf(r) > 0) ?? [];
  const last = runs.at(-1);
  return (
    <Link
      // A new project starts where its first document goes.
      href={p.document_count ? `/projects/${p.id}/dashboard` : `/projects/${p.id}`}
      onPointerMove={interactive.onPointerMove}
      className={cn(interactive.className, "group flex h-full min-h-56 flex-col p-5")}
    >
      <span className="flex items-start gap-3">
        <Initials name={p.name} className="size-10 text-sm" />
        <span className="min-w-0 flex-1">
          <span className="block font-semibold tracking-tight break-words">{p.name}</span>
          <span className="line-clamp-2 text-sm text-muted-foreground">{p.description || "No description"}</span>
        </span>
        <ArrowRight
          aria-hidden
          className="size-4 -translate-x-1 text-muted-foreground opacity-0 transition group-hover:translate-x-0 group-hover:opacity-100"
        />
      </span>
      <span className="mt-auto flex h-14 items-end justify-between gap-6 pt-5">
        {!data ? (
          <Skeleton className="h-8 w-full" />
        ) : last ? (
          <>
            <span>
              <span className="block text-2xl leading-7 font-semibold tracking-tight">{rateOf(last)}%</span>
              <span className="text-xs text-muted-foreground">passed in run {last.number}</span>
            </span>
            <Sparkline values={runs.map(rateOf)} className="mr-1 mb-1 max-w-32 flex-1 text-chart-passed" />
          </>
        ) : (
          <span className="text-sm text-muted-foreground">No test run yet</span>
        )}
      </span>
      <span className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 border-t pt-4 text-xs text-muted-foreground [&_svg]:size-3.5">
        <span className="inline-flex items-center gap-1.5">
          <FileText aria-hidden /> {plural(p.document_count, "document")}
        </span>
        {data && (
          <>
            <span className="inline-flex items-center gap-1.5">
              <Bug aria-hidden /> {plural(data.open_bugs, "open bug")}
            </span>
            <Badge tone={VERDICTS[data.verdict].tone} className="ml-auto">
              {VERDICTS[data.verdict].label}
            </Badge>
          </>
        )}
      </span>
    </Link>
  );
}

function CardsSkeleton() {
  return (
    <Loading className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {[0, 1, 2].map((n) => (
        <Skeleton key={n} className="h-56 rounded-xl" />
      ))}
    </Loading>
  );
}

function NewProject() {
  const router = useRouter();
  return (
    <FormDialog
      trigger={
        <Button>
          <Plus /> New project
        </Button>
      }
      title="New project"
      action="Create project"
      onSubmit={async (form) => {
        const project = await api<Project>("/projects", "POST", Object.fromEntries(form));
        router.push(`/projects/${project.id}`);
      }}
    >
      <Field label="Name">{(id) => <Input id={id} name="name" required maxLength={200} />}</Field>
      <Field label="Description (optional)">
        {(id) => <Textarea id={id} name="description" rows={3} maxLength={2000} />}
      </Field>
    </FormDialog>
  );
}
