"use client";

import { Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { BugDialog } from "@/components/bug-dialog";
import { BUG_STATUS, SeverityLabel } from "@/components/bug-labels";
import { useProject } from "@/components/project-frame";
import { TrackerSettings } from "@/components/tracker-settings";
import { Button } from "@/components/ui/button";
import { FormError, Input, Select } from "@/components/ui/field";
import { useApi, type BugSummary } from "@/lib/api";

export default function BugsPage() {
  const project = useProject();
  const router = useRouter();
  const path = `${project.path}/bugs`;
  const { data: bugs, error } = useApi<BugSummary[]>(path);
  const [show, setShow] = useState("open");
  const [search, setSearch] = useState("");

  const words = search.trim().toLowerCase();
  const shown = bugs?.filter(
    (b) =>
      (show === "all" || (show === "open" ? b.status === "draft" || b.status === "confirmed" : b.status === show)) &&
      (!words || `bug-${b.number} ${b.title} ${b.external_key ?? ""}`.toLowerCase().includes(words)),
  );

  return (
    <main className="mx-auto w-full max-w-5xl px-4 py-8 sm:px-6">
      <h1 className="text-2xl font-semibold tracking-tight">Bugs</h1>
      <p className="mt-1 max-w-prose text-muted-foreground">
        QAMind writes them when you investigate the failures of a test run. Check a draft before you send it to
        developers.
      </p>
      {project.canEdit && (
        <div className="mt-6">
          <BugDialog
            path={path}
            onSaved={(bug) => router.push(`${path}/${bug.id}`)}
            trigger={
              <Button variant="outline">
                <Plus /> New bug
              </Button>
            }
          />
        </div>
      )}
      <FormError>{error?.message}</FormError>
      {bugs?.length === 0 && (
        <p className="mt-6 text-muted-foreground">
          No bugs yet. Open a run with failures under{" "}
          <Link href={`${project.path}/runs`} className="text-primary underline underline-offset-4">
            Runs
          </Link>{" "}
          and choose Investigate failures.
        </p>
      )}
      {!!bugs?.length && (
        <>
          <div className="mt-6 grid gap-3 sm:grid-cols-[1fr_13rem]">
            <Input
              type="search"
              aria-label="Search bugs"
              placeholder="Search by title or number"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <Select aria-label="Status" value={show} onChange={(e) => setShow(e.target.value)}>
              <option value="open">Drafts and confirmed</option>
              {Object.entries(BUG_STATUS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
              <option value="all">All</option>
            </Select>
          </div>
          {shown?.length === 0 && <p className="mt-4 text-muted-foreground">No bug matches these filters.</p>}
          {!!shown?.length && (
            <ul className="mt-4 divide-y rounded-lg border bg-card">
              {shown.map((b) => (
                <li key={b.id} className="flex items-baseline gap-4 px-5 py-3">
                  <div className="min-w-0 flex-1">
                    <Link href={`${path}/${b.id}`} className="font-medium break-words text-primary hover:underline">
                      {b.title}
                    </Link>
                    <p className="text-sm text-muted-foreground">
                      BUG-{b.number}, {BUG_STATUS[b.status].toLowerCase()}
                      {b.external_key && `, sent as ${b.external_key}`}
                      {b.occurrences > 1 && `, seen in ${b.occurrences} runs`}
                      {b.duplicate !== null && b.duplicate >= 50 && !b.external_key && `, ${b.duplicate}% likely a duplicate`}
                    </p>
                  </div>
                  <SeverityLabel severity={b.severity} />
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      <TrackerSettings />
    </main>
  );
}
