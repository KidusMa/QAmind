"use client";

import { Gauge } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useProject } from "@/components/layout/project-frame";
import { SpeedArt } from "@/components/shared/art";
import { FormDialog } from "@/components/shared/form-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Details } from "@/components/ui/details";
import { Checkbox, Field, Input, Textarea } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { Empty } from "@/components/ui/states";
import { api, useApi, type Assessment, type LoadKind, type PerformanceReport, type TestCase } from "@/lib/api";
import { plural } from "@/lib/utils";
import { AssessmentList } from "./parts";
import { PermissionNote, usePermission } from "./permission";

const KINDS: Record<LoadKind, { label: string; hint: string; seconds: number }> = {
  load: { label: "Load", hint: "The number of users you expect", seconds: 60 },
  scalability: { label: "Scalability", hint: "More and more users, up to your number", seconds: 90 },
  stress: { label: "Stress", hint: "Beyond your number, until it breaks, and whether it recovers", seconds: 120 },
  endurance: { label: "Endurance", hint: "The same load for long, to find leaks", seconds: 900 },
};

export function PerformancePage() {
  const start = <StartTest />;
  return (
    <AssessmentList
      agent="performance"
      section="performance"
      title="Performance"
      description="How fast your application is with many users, how many it can take, and what slows it down."
      start={start}
      above={<PermissionNote what="Load tests send a lot of traffic, so they need an owner’s permission." />}
      result={{
        header: "Result",
        cell: (a) => (
          <span className="flex flex-wrap items-center gap-2">
            <Badge tone={a.verdict === "passed" ? "good" : "bad"}>
              {a.verdict === "passed" ? "Within the limits" : "Outside the limits"}
            </Badge>
            {a.capacity && <span className="text-muted-foreground">up to {plural(a.capacity.users, "user")}</span>}
          </span>
        ),
      }}
      empty={
        <Empty art={<SpeedArt />} title="Nothing was measured yet" action={start}>
          QAMind sends the requests of your API tests, as many users at once would.
        </Empty>
      }
    />
  );
}

function StartTest() {
  const project = useProject();
  const router = useRouter();
  const permission = usePermission();
  const { data: tests } = useApi<TestCase[]>(`${project.path}/tests`, { revalidateOnFocus: false });
  const [kind, setKind] = useState<LoadKind>("load");
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());
  const [changing, setChanging] = useState(false);
  if (!project.canEdit) return null;
  const usable = tests?.filter((t) => t.script?.type === "api" && (changing || !t.changes_data)) ?? [];
  const chosen = usable.filter((t) => picked.has(t.id));
  const most = permission?.max_users ?? 20;

  async function submit(form: FormData) {
    const pages = String(form.get("pages") ?? "")
      .split("\n")
      .map((p) => p.trim())
      .filter(Boolean);
    const started = await api<Assessment<PerformanceReport>>(`${project.path}/performance-tests`, "POST", {
      kind,
      users: Number(form.get("users")),
      seconds: Number(form.get("seconds")),
      pause_ms: Number(form.get("pause")),
      tests: chosen.map((t) => t.id),
      pages,
      include_changes: changing,
    });
    router.push(`${project.path}/performance/${started.id}`);
  }

  return (
    <FormDialog
      trigger={
        <Button disabled={!permission?.allowed}>
          <Gauge /> Test the performance
        </Button>
      }
      title="Test the performance"
      description={`Traffic goes to ${[permission?.api_url, permission?.app_url].filter(Boolean).join(" and ")}.`}
      action="Start"
      onSubmit={submit}
      wide
    >
      <Field label="Kind of test" hint={KINDS[kind].hint}>
        {(id) => (
          <Select
            id={id}
            value={kind}
            onChange={(v) => setKind(v as LoadKind)}
            options={Object.entries(KINDS).map(([value, k]) => ({ value, label: k.label }))}
          />
        )}
      </Field>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Users at once" hint={`At most ${most}`}>
          {(id) => (
            <Input id={id} name="users" type="number" required min={1} max={most} defaultValue={Math.min(10, most)} />
          )}
        </Field>
        <Field label="Seconds" hint="10 to 1,800">
          {(id) => (
            <Input
              key={kind}
              id={id}
              name="seconds"
              type="number"
              required
              min={10}
              max={1800}
              defaultValue={KINDS[kind].seconds}
            />
          )}
        </Field>
        <Field label="Pause, in ms" hint="Between two requests of a user">
          {(id) => <Input id={id} name="pause" type="number" required min={0} max={60000} defaultValue={500} />}
        </Field>
      </div>
      <Details summary={chosen.length ? `${plural(chosen.length, "API test")} chosen` : "API tests: those that only read"}>
        <div className="mt-2 grid gap-2 pl-6 text-sm">
          <label className="flex items-start gap-2">
            <Checkbox className="mt-0.5" checked={changing} onChange={(e) => setChanging(e.target.checked)} />
            Also show tests that change data. Every user sends them again and again.
          </label>
          {usable.length === 0 && <p className="text-muted-foreground">This project has none yet.</p>}
          <ul className="grid max-h-52 gap-1.5 overflow-y-auto">
            {usable.map((t) => (
              <li key={t.id}>
                <label className="flex items-start gap-2">
                  <Checkbox
                    className="mt-0.5"
                    checked={picked.has(t.id)}
                    onChange={(e) => {
                      const next = new Set(picked);
                      if (e.target.checked) next.add(t.id);
                      else next.delete(t.id);
                      setPicked(next);
                    }}
                  />
                  <span className="min-w-0 break-words">
                    TC-{t.number}: {t.title}
                  </span>
                </label>
              </li>
            ))}
          </ul>
        </div>
      </Details>
      {permission?.app_url && (
        <Field label="Pages" hint="One path on each line, such as /login">
          {(id) => <Textarea id={id} name="pages" rows={2} defaultValue="/" className="font-mono text-xs sm:text-xs" />}
        </Field>
      )}
    </FormDialog>
  );
}
