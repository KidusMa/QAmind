"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, use } from "react";
import { useApi, type Project } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Shell } from "./shell";

const ProjectContext = createContext<Project | null>(null);

export function useProject() {
  const project = use(ProjectContext);
  if (!project) throw new Error("useProject needs a project page");
  return {
    ...project,
    path: `/projects/${project.id}`,
    canEdit: project.role !== "viewer",
    isOwner: project.role === "owner",
  };
}

export function ProjectFrame({ projectId, children }: { projectId: string; children: React.ReactNode }) {
  return (
    <Shell>
      <Frame projectId={projectId}>{children}</Frame>
    </Shell>
  );
}

function Frame({ projectId, children }: { projectId: string; children: React.ReactNode }) {
  const pathname = usePathname();
  const { data: project, error } = useApi<Project>(`/projects/${projectId}`);
  if (!project) {
    return (
      <p className="p-8 text-muted-foreground" role="status">
        {error ? error.message : "Loading…"}
      </p>
    );
  }
  const base = `/projects/${project.id}`;
  const links = [
    { href: `${base}/dashboard`, label: "Dashboard" },
    { href: base, label: "Documents", active: pathname === base || pathname.startsWith(`${base}/documents`) },
    { href: `${base}/designs`, label: "Designs", active: pathname.startsWith(`${base}/designs`) },
    { href: `${base}/tests`, label: "Tests" },
    { href: `${base}/changes`, label: "Regression", active: pathname.startsWith(`${base}/changes`) },
    { href: `${base}/runs`, label: "Runs", active: pathname.startsWith(`${base}/runs`) },
    { href: `${base}/bugs`, label: "Bugs", active: pathname.startsWith(`${base}/bugs`) },
    { href: `${base}/knowledge`, label: "Knowledge base" },
    ...(project.role === "owner"
      ? [
          { href: `${base}/activity`, label: "Activity" },
          { href: `${base}/settings`, label: "Settings" },
        ]
      : []),
  ];
  return (
    <ProjectContext value={project}>
      <div className="flex flex-wrap items-end justify-between gap-x-8 border-b bg-card px-4 sm:px-6">
        <p className="py-3 font-semibold">{project.name}</p>
        <nav aria-label="Project" className="-mb-px flex max-w-full gap-5 overflow-x-auto">
          {links.map(({ href, label, active = pathname === href }) => (
            <Link
              key={href}
              href={href}
              aria-current={active ? "page" : undefined}
              className={cn(
                "border-b-2 border-transparent py-3 text-sm whitespace-nowrap text-muted-foreground hover:text-foreground",
                active && "border-primary font-medium text-foreground",
              )}
            >
              {label}
            </Link>
          ))}
        </nav>
      </div>
      {children}
    </ProjectContext>
  );
}
