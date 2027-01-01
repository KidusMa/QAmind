"use client";

import { createContext, use } from "react";
import { useApi, type Project } from "@/lib/api";
import { DetailSkeleton } from "../ui/skeleton";
import { LoadError } from "../ui/states";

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

/** Loads the project once for every page in it. */
export function ProjectFrame({ projectId, children }: { projectId: string; children: React.ReactNode }) {
  const { data: project, error } = useApi<Project>(`/projects/${projectId}`);
  if (!project) {
    return error ? <LoadError error={error} className="mx-auto my-16 w-full max-w-lg" /> : <DetailSkeleton />;
  }
  return <ProjectContext value={project}>{children}</ProjectContext>;
}
