"use client";

import { Columns3, List, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useProject } from "@/components/layout/project-frame";
import { BugArt } from "@/components/shared/art";
import { Page, PageHeader } from "@/components/shared/page";
import { Button } from "@/components/ui/button";
import { DataTable, type Column } from "@/components/ui/data-table";
import { SearchInput } from "@/components/ui/field";
import { Segmented } from "@/components/ui/segmented";
import { optionsOf, Select } from "@/components/ui/select";
import { TableSkeleton } from "@/components/ui/skeleton";
import { Empty, LoadError, StaleNote } from "@/components/ui/states";
import { useApi, type BugSummary } from "@/lib/api";
import { useStored } from "@/lib/use-stored";
import { ago, when } from "@/lib/utils";
import { BugBoard } from "./bug-board";
import { BugDialog } from "./bug-dialog";
import { BUG_STATUS, SEVERITY_RANK, SeverityLabel, StatusBadge } from "./bug-labels";
import { TrackerSettings } from "./tracker-settings";

export function BugsPage() {
  const project = useProject();
  const router = useRouter();
  const path = `${project.path}/bugs`;
  const { data: bugs, error, mutate } = useApi<BugSummary[]>(path);
  const [view, setView] = useStored<"list" | "board">("qamind:bugs-view", "list", { raw: true });
  const [show, setShow] = useState("open");
  const [search, setSearch] = useState("");

  const words = search.trim().toLowerCase();
  const matching = bugs?.filter((b) => `bug-${b.number} ${b.title} ${b.external_key ?? ""}`.toLowerCase().includes(words));
  const shown = matching?.filter(
    (b) => show === "all" || (show === "open" ? b.status === "draft" || b.status === "confirmed" : b.status === show),
  );

  const columns: Column<BugSummary>[] = [
    {
      id: "title",
      header: "Bug",
      sort: (b) => b.number,
      cell: (b) => (
        <>
          <Link href={`${path}/${b.id}`} className="font-medium break-words hover:text-primary hover:underline">
            {b.title}
          </Link>
          <p className="mt-0.5 text-muted-foreground">
            <span className="font-mono text-xs">BUG-{b.number}</span>
            <span className="sm:hidden">, {BUG_STATUS[b.status].toLowerCase()}</span>
            {b.external_key && `, sent as ${b.external_key}`}
            {b.occurrences > 1 && `, seen in ${b.occurrences} runs`}
            {b.duplicate !== null && b.duplicate >= 50 && !b.external_key && `, ${b.duplicate}% likely a duplicate`}
          </p>
        </>
      ),
    },
    {
      id: "status",
      header: "Status",
      className: "max-sm:hidden",
      sort: (b) => BUG_STATUS[b.status],
      cell: (b) => <StatusBadge status={b.status} />,
    },
    {
      id: "severity",
      header: "Severity",
      sort: (b) => SEVERITY_RANK[b.severity],
      cell: (b) => <SeverityLabel severity={b.severity} />,
    },
    {
      id: "added",
      header: "Added",
      className: "max-md:hidden whitespace-nowrap text-muted-foreground",
      sort: (b) => b.created_at,
      cell: (b) => (
        <time dateTime={b.created_at} title={when(b.created_at)}>
          {ago(b.created_at)}
        </time>
      ),
    },
  ];

  const add = project.canEdit && (
    <BugDialog
      path={path}
      onSaved={(bug) => router.push(`${path}/${bug.id}`)}
      trigger={
        <Button variant={bugs?.length ? "default" : "outline"}>
          <Plus /> New bug
        </Button>
      }
    />
  );

  return (
    <Page>
      <PageHeader
        title="Bugs"
        description="QAMind writes them when you investigate the failures of a test run. Check a draft before you send it to developers."
      >
        {!!bugs?.length && add}
      </PageHeader>
      {!bugs && (error ? <LoadError error={error} /> : <TableSkeleton />)}
      {bugs && <StaleNote error={error} />}
      {bugs?.length === 0 && (
        <Empty
          art={<BugArt />}
          title="No bugs yet"
          action={
            <>
              <Button asChild>
                <Link href={`${project.path}/runs`}>Go to runs</Link>
              </Button>
              {add}
            </>
          }
        >
          Open a run with failures and choose Investigate failures. QAMind finds the causes and writes the reports.
        </Empty>
      )}
      {!!bugs?.length && (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-3">
            <SearchInput
              className="min-w-52 flex-1"
              aria-label="Search bugs"
              placeholder="Search by title or number"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            {view === "list" && (
              <Select
                aria-label="Status"
                className="w-52"
                value={show}
                onChange={setShow}
                options={[
                  { value: "open", label: "Drafts and confirmed" },
                  ...optionsOf(BUG_STATUS),
                  { value: "all", label: "All" },
                ]}
              />
            )}
            <Segmented
              label="View"
              value={view}
              onChange={setView}
              options={[
                {
                  value: "list",
                  label: (
                    <>
                      <List aria-hidden /> List
                    </>
                  ),
                },
                {
                  value: "board",
                  label: (
                    <>
                      <Columns3 aria-hidden /> Board
                    </>
                  ),
                },
              ]}
            />
          </div>
          {view === "board" ? (
            <BugBoard bugs={matching ?? []} path={path} canEdit={project.canEdit} onChanged={(next) => mutate(next, { revalidate: true })} all={bugs} />
          ) : shown?.length ? (
            <DataTable label="Bugs" rows={shown} columns={columns} />
          ) : (
            <p className="text-muted-foreground">No bug matches these filters.</p>
          )}
        </>
      )}
      <TrackerSettings />
    </Page>
  );
}
