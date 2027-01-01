"use client";

import Link from "next/link";
import { useProject } from "@/components/layout/project-frame";
import { useApi, type TestingPermission } from "@/lib/api";

export function usePermission() {
  const project = useProject();
  return useApi<TestingPermission>(`${project.path}/testing-permission`).data;
}

/** Says why nothing can be sent to the application yet, and where to change that. */
export function PermissionNote({ what }: { what: string }) {
  const project = useProject();
  const permission = usePermission();
  if (!permission || permission.allowed) return null;
  const known = permission.app_url || permission.api_url;
  return (
    <p className="mb-5 rounded-lg border bg-muted/50 px-4 py-3 text-sm text-muted-foreground">
      <span className="font-medium text-foreground">{what} </span>
      {!known ? (
        <>
          First set the addresses under{" "}
          <Link href={`${project.path}/runs`} className="text-primary underline underline-offset-4">
            Runs
          </Link>
          .{" "}
        </>
      ) : null}
      {project.isOwner ? (
        <>
          {known ? "Allow it" : "Then allow it"} for your test system under{" "}
          <Link href={`${project.path}/settings#active-testing`} className="text-primary underline underline-offset-4">
            Settings
          </Link>
          .
        </>
      ) : (
        "An owner of this project can allow it for your test system under Settings."
      )}
    </p>
  );
}
