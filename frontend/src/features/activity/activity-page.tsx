"use client";

import { useState } from "react";
import { useProject } from "@/components/layout/project-frame";
import { Page, PageHeader } from "@/components/shared/page";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DateRangePicker, inRange, type DateRange } from "@/components/ui/date-range";
import { FormError, SearchInput } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { TableSkeleton } from "@/components/ui/skeleton";
import { LoadError, StaleNote } from "@/components/ui/states";
import { api, messageOf, useApi, type AuditEvent } from "@/lib/api";
import { doneOf, kindOf, TOPICS, whoOf } from "./actions";
import { Timeline } from "./timeline";

const PAGE = 50;

const dayOf = (iso: string) =>
  new Date(iso).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });

export function ActivityPage() {
  const project = useProject();
  const path = `${project.path}/activity`;
  const { data: latest, error } = useApi<AuditEvent[]>(path);
  const [older, setOlder] = useState<AuditEvent[]>([]);
  const [complete, setComplete] = useState(false);
  const [moreError, setMoreError] = useState("");
  const [busy, setBusy] = useState(false);
  const [topic, setTopic] = useState("all");
  const [range, setRange] = useState<DateRange>();
  const [search, setSearch] = useState("");

  const seen = new Set(latest?.map((e) => e.id));
  const events = [...(latest ?? []), ...older.filter((e) => !seen.has(e.id))];
  const words = search.trim().toLowerCase();
  const shown = events.filter(
    (e) =>
      (topic === "all" || TOPICS[topic].kinds.includes(kindOf(e))) &&
      inRange(e.created_at, range) &&
      (!words || `${whoOf(e)} ${doneOf(e)} ${e.target}`.toLowerCase().includes(words)),
  );
  const days = Map.groupBy(shown, (e) => dayOf(e.created_at));
  const more = latest?.length === PAGE && !complete;

  async function load() {
    setMoreError("");
    setBusy(true);
    try {
      const page = await api<AuditEvent[]>(`${path}?before=${events.at(-1)?.id}`);
      setOlder((all) => [...all, ...page]);
      setComplete(page.length < PAGE);
    } catch (e) {
      setMoreError(messageOf(e));
    }
    setBusy(false);
  }

  if (!project.isOwner) return <Page className="text-muted-foreground">Only owners can see the activity of a project.</Page>;
  return (
    <Page narrow>
      <PageHeader title="Activity" description="Who did what in this project, newest first." />
      {!latest && (error ? <LoadError error={error} /> : <TableSkeleton />)}
      {latest && (
        <>
          <StaleNote error={error} />
          <div className="mb-6 grid gap-3 sm:grid-cols-[1fr_14rem_auto]">
            <SearchInput
              aria-label="Search activity"
              placeholder="Search by person or name"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <Select
              aria-label="About"
              value={topic}
              onChange={setTopic}
              options={[
                { value: "all", label: "Everything" },
                ...Object.entries(TOPICS).map(([value, t]) => ({ value, label: t.label })),
              ]}
            />
            <DateRangePicker value={range} onChange={setRange} />
          </div>
          {shown.length === 0 && (
            <p className="text-muted-foreground">
              {more ? "Nothing in the latest events matches. Show older activity to look further back." : "Nothing matches these filters."}
            </p>
          )}
          <div className="grid gap-6">
            {[...days].map(([name, list]) => (
              <section key={name} aria-label={name}>
                <h2 className="mb-2 text-sm font-medium text-muted-foreground">{name}</h2>
                <Card className="p-5">
                  <Timeline events={list} />
                </Card>
              </section>
            ))}
          </div>
          <FormError>{moreError}</FormError>
          {more && (
            <Button variant="outline" className="mt-6" busy={busy} onClick={load}>
              Show older activity
            </Button>
          )}
        </>
      )}
    </Page>
  );
}
