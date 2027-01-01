"use client";

import { useState } from "react";
import { useProject } from "@/components/project-frame";
import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/field";
import { api, messageOf, useApi, type AuditEvent } from "@/lib/api";
import { when } from "@/lib/utils";

const PAGE = 50;
const ACTIONS: Record<string, string> = {
  "project.created": "created the project",
  "project.updated": "changed the project details of",
  "document.added": "added",
  "document.deleted": "deleted",
  "analysis.started": "started an analysis of",
  "design.added": "added the design",
  "design.refreshed": "imported again",
  "design.deleted": "deleted the design",
  "review.started": "started a review of",
  "tests.generated": "generated tests from",
  "test.added": "added the test",
  "test.changed": "changed the test",
  "test.deleted": "deleted",
  "change.added": "planned tests for the change",
  "change.deleted": "deleted the change",
  "gate.changed": "changed what a release needs to",
  "key.created": "created the pipeline key",
  "key.deleted": "deleted the pipeline key",
  "run.started": "started",
  "run.cancelled": "stopped",
  "run.deleted": "deleted",
  "run.investigated": "investigated the failures of",
  "bug.added": "added the bug",
  "bug.changed": "changed the bug",
  "bug.draft": "reopened as a draft",
  "bug.confirmed": "confirmed the bug",
  "bug.fixed": "marked as fixed",
  "bug.rejected": "marked as not a bug",
  "bug.deleted": "deleted the bug",
  "bug.sent": "sent the bug",
  "tracker.connected": "connected the issue tracker",
  "tracker.disconnected": "disconnected",
  "environment.changed": "changed where tests run to",
  "variable.set": "set the test variable",
  "variable.deleted": "deleted the test variable",
  "figma.connected": "connected Figma",
  "figma.disconnected": "disconnected Figma",
  "design_system.updated": "set the design system to",
  "design_system.removed": "removed the design system",
  "member.added": "added",
  "member.role_changed": "changed the role of",
  "member.removed": "removed",
};

export default function ActivityPage() {
  const project = useProject();
  const path = `${project.path}/activity`;
  const { data: latest, error } = useApi<AuditEvent[]>(path);
  const [older, setOlder] = useState<AuditEvent[]>([]);
  const [complete, setComplete] = useState(false);
  const [moreError, setMoreError] = useState("");
  const seen = new Set(latest?.map((e) => e.id));
  const events = [...(latest ?? []), ...older.filter((e) => !seen.has(e.id))];

  async function more() {
    setMoreError("");
    try {
      const page = await api<AuditEvent[]>(`${path}?before=${events.at(-1)?.id}`);
      setOlder((all) => [...all, ...page]);
      setComplete(page.length < PAGE);
    } catch (e) {
      setMoreError(messageOf(e));
    }
  }

  return (
    <main className="mx-auto w-full max-w-3xl px-4 py-8 sm:px-6">
      <h1 className="text-2xl font-semibold tracking-tight">Activity</h1>
      <FormError>{error?.message}</FormError>
      <ul className="mt-6 divide-y rounded-lg border bg-card">
        {events.map((e) => (
          <li key={e.id} className="flex flex-wrap justify-between gap-x-6 gap-y-1 px-5 py-3 text-sm">
            <span className="min-w-0 break-words">
              <span className="font-medium">{e.user?.name ?? (e.target.includes(", with the key ") ? "A pipeline" : "Deleted account")}</span> {ACTIONS[e.action] ?? e.action}{" "}
              {e.target}
            </span>
            <time dateTime={e.created_at} className="text-muted-foreground">
              {when(e.created_at)}
            </time>
          </li>
        ))}
      </ul>
      <FormError>{moreError}</FormError>
      {latest?.length === PAGE && !complete && (
        <Button variant="outline" className="mt-4" onClick={more}>
          Show older activity
        </Button>
      )}
    </main>
  );
}
