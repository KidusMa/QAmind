"use client";

import { Download, Pencil, Play, Plus, Sparkles, Star, StarOff, Trash2, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useProject } from "@/components/layout/project-frame";
import { AgentLog, AgentProgress, API_TEST_STEPS, TEST_CASE_STEPS } from "@/components/shared/agent-steps";
import { TestArt } from "@/components/shared/art";
import { Confirm } from "@/components/shared/confirm";
import { FormDialog } from "@/components/shared/form-dialog";
import { Page, PageHeader } from "@/components/shared/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DataTable, type Column } from "@/components/ui/data-table";
import { Dialog, DialogContent, DialogTrigger, Drawer } from "@/components/ui/dialog";
import { Checkbox, Field, FormError, SearchInput, Textarea } from "@/components/ui/field";
import { optionsOf, Select, type OptionGroup } from "@/components/ui/select";
import { TableSkeleton } from "@/components/ui/skeleton";
import { Empty, LoadError, StaleNote } from "@/components/ui/states";
import { toast } from "@/components/ui/toast";
import {
  api,
  CATEGORIES,
  isActive,
  messageOf,
  useApi,
  type DesignListed,
  type Doc,
  type Generation,
  type Run,
  type TestCase,
} from "@/lib/api";
import { useStored } from "@/lib/use-stored";
import { cn, plural } from "@/lib/utils";
import { SeverityLabel } from "@/features/bugs/bug-labels";
import { chooseSamples, SamplesCard } from "./samples";
import { TestDialog } from "./test-dialog";

type Kind = "browser" | "api" | "manual";
const KIND_NAMES: Record<Kind, string> = { browser: "Browser", api: "API", manual: "Manual" };
const kindOf = (test: TestCase): Kind => test.script?.type ?? "manual";

const LEVEL_RANK = { high: 0, medium: 1, low: 2 };

/** The steps in words. A browser test that nobody described in words shows its own steps. */
const stepsOf = (test: TestCase) =>
  test.steps.length || test.script?.type !== "browser" ? test.steps : test.script.lines;

/** A column of text. Long text is cut, and opening the test shows all of it. */
const textColumn = (id: string, header: string, className: string, text: (test: TestCase) => string): Column<TestCase> => ({
  id,
  header,
  className: cn("max-md:hidden", className),
  cell: (t) => <p className="line-clamp-8 break-words whitespace-pre-line text-muted-foreground">{text(t) || "–"}</p>,
});

export function TestsPage({ linked }: { linked: string | null }) {
  const project = useProject();
  const path = `${project.path}/tests`;
  const { data: loaded, error, mutate } = useApi<TestCase[]>(path);
  const { data: generation, error: generationError, mutate: reloadGeneration } = useApi<Generation | null>(`${path}/generations/latest`, {
    refreshInterval: (latest) => (isActive(latest?.status) ? 1000 : 0),
    onSuccess: (latest) => {
      if (latest && !isActive(latest.status)) mutate();
    },
  });
  // Wait for both, so that nothing jumps.
  const tests = generation === undefined && !generationError ? undefined : loaded;
  const [kind, setKind] = useState("all");
  const [category, setCategory] = useState("all");
  const [search, setSearch] = useState("");
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());
  const [openId, setOpenId] = useState(linked);

  const words = search.trim().toLowerCase();
  const shown = (tests ?? []).filter(
    (t) =>
      (kind === "all" || kindOf(t) === kind) &&
      (category === "all" || t.category === category) &&
      (!words || `tc-${t.number} ${t.title}`.toLowerCase().includes(words)),
  );
  const selected = shown.filter((t) => picked.has(t.id));
  const chosen = selected.length ? selected : shown;
  const running = isActive(generation?.status);
  const open = tests?.find((t) => t.id === openId);
  const filtered = kind !== "all" || category !== "all" || words;

  function pick(ids: string[], on: boolean) {
    const next = new Set(picked);
    for (const id of ids) {
      if (on) next.add(id);
      else next.delete(id);
    }
    setPicked(next);
  }

  const columns: Column<TestCase>[] = [
    {
      id: "priority",
      header: "Priority",
      className: "max-md:hidden whitespace-nowrap",
      sort: (t) => LEVEL_RANK[t.priority],
      cell: (t) => <SeverityLabel severity={t.priority} kind="priority" />,
    },
    {
      id: "title",
      header: "Test Scenario",
      className: "md:w-[17%]",
      sort: (t) => t.number,
      cell: (t) => (
        <>
          <button
            onClick={() => setOpenId(t.id)}
            className="cursor-pointer rounded text-left font-medium break-words transition-colors hover:text-primary"
          >
            {t.title}
          </button>
          <p className="mt-0.5 text-muted-foreground">
            <span className="font-mono text-xs">TC-{t.number}</span>, {CATEGORIES[t.category].toLowerCase()}
            <span className="md:hidden">, {t.priority} priority</span>, {t.script?.type === "api" ? "API" : kindOf(t)}
            {t.changes_data && ", changes data"}
            {t.sample && ", sample"}
          </p>
        </>
      ),
    },
    textColumn("description", "Descriptions", "md:w-[17%]", (t) => t.description),
    textColumn("preconditions", "Preconditions", "md:w-[14%]", (t) => t.preconditions.join("\n")),
    textColumn("steps", "Test Steps", "md:w-[20%]", (t) =>
      [
        ...stepsOf(t).map((step, n) => `${n + 1}. ${step}`),
        ...(t.test_data.length ? ["Test data:", ...t.test_data.map((d) => `${d.name}: ${d.value}`)] : []),
      ].join("\n"),
    ),
    textColumn("expected", "Expected Result", "md:w-[15%]", (t) => t.expected),
    textColumn("actual", "Actual Result", "md:w-[11%]", (t) => t.actual),
  ];

  const add = project.canEdit && (
    <>
      <TestDialog
        path={path}
        onSaved={async (test) => {
          await mutate();
          setOpenId(test.id); // it can be on another page of the table
        }}
        trigger={
          <Button variant="outline">
            <Plus /> New test
          </Button>
        }
      />
      <GenerateDialog
        path={path}
        busy={running}
        samples={(tests ?? []).filter((t) => t.sample)}
        onStarted={() => reloadGeneration()}
      />
    </>
  );

  return (
    <Page className="max-w-[100rem]">
      <PageHeader
        title="Tests"
        description="QAMind writes them from your documents, designs and API descriptions. You can change every one."
      >
        {!!tests?.length && add}
      </PageHeader>
      {!tests && (error ? <LoadError error={error} /> : <TableSkeleton rows={8} />)}
      {tests && <StaleNote error={error} />}
      {generation && <GenerationStatus generation={generation} />}
      {tests && <SamplesCard path={path} tests={tests} onOpen={setOpenId} onSaved={() => mutate()} />}
      {tests?.length === 0 && !running && (
        <Empty art={<TestArt />} title="No tests yet" action={add}>
          Generate them from a document or a design. From an API description you get tests that QAMind can run right away.
        </Empty>
      )}
      {!!tests?.length && (
        <>
          <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-[1fr_11rem_12rem]">
            <SearchInput
              className="max-md:col-span-2"
              aria-label="Search tests"
              placeholder="Search by scenario or number"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <Select
              aria-label="Type"
              value={kind}
              onChange={setKind}
              options={[{ value: "all", label: "All types" }, ...optionsOf(KIND_NAMES)]}
            />
            <Select
              aria-label="Category"
              value={category}
              onChange={setCategory}
              options={[{ value: "all", label: "All categories" }, ...optionsOf(CATEGORIES)]}
            />
          </div>
          <DataTable
            label="Tests"
            wide
            rows={shown}
            columns={columns}
            onOpen={(t) => setOpenId(t.id)}
            selection={{ picked, onPick: pick, nameOf: (id) => `TC-${tests.find((t) => t.id === id)?.number}` }}
            toolbar={
              <div className="glass sticky top-14 z-10 flex flex-wrap items-center gap-x-2 gap-y-2 border-b px-5 py-2">
                <label className="mr-auto flex cursor-pointer items-center gap-3 text-sm">
                  <Checkbox
                    checked={shown.length > 0 && selected.length === shown.length}
                    onChange={(e) =>
                      pick(
                        shown.map((t) => t.id),
                        e.target.checked,
                      )
                    }
                  />
                  <span aria-live="polite">
                    {selected.length ? `${selected.length} of ${shown.length} selected` : plural(shown.length, "test")}
                  </span>
                </label>
                <ExportDialog path={path} tests={chosen} all={chosen.length === tests.length} />
                {project.canEdit && (
                  <>
                    {selected.some((t) => !t.sample) && (
                      <Button variant="ghost" onClick={() => chooseSamples(path, selected, true, () => mutate())}>
                        <Star /> Use as samples
                      </Button>
                    )}
                    {selected.length > 0 && (
                      <Confirm
                        trigger={
                          <Button variant="ghost">
                            <Trash2 /> Delete
                          </Button>
                        }
                        title={`Delete ${plural(selected.length, "test")}?`}
                        description="Results of earlier runs stay. This can't be undone."
                        action="Delete"
                        done={`${plural(selected.length, "test")} deleted`}
                        onConfirm={async () => {
                          await api(`${path}/delete`, "POST", { ids: selected.map((t) => t.id) });
                          await mutate();
                        }}
                      />
                    )}
                    <RunDialog tests={chosen} />
                  </>
                )}
              </div>
            }
          />
          {shown.length === 0 && filtered && (
            <p className="mt-6 text-center text-sm text-muted-foreground">
              No test matches these filters.{" "}
              <button
                className="text-primary underline underline-offset-4"
                onClick={() => {
                  setKind("all");
                  setCategory("all");
                  setSearch("");
                }}
              >
                Show all
              </button>
            </p>
          )}
        </>
      )}
      <Drawer
        open={!!open}
        onOpenChange={() => setOpenId(null)}
        title={open?.title ?? ""}
        description={
          open && (
            <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="font-mono text-xs">TC-{open.number}</span>
              {CATEGORIES[open.category]}
              <SeverityLabel severity={open.priority} kind="priority" />
              <Badge tone={open.script ? "good" : "neutral"}>{KIND_NAMES[kindOf(open)]}</Badge>
              {open.changes_data && <Badge tone="warning">Changes data</Badge>}
              {open.sample && <Badge tone="good">Sample</Badge>}
            </span>
          )
        }
        actions={
          open &&
          project.canEdit && (
            <>
              <TestDialog
                // Start from the saved values again after a change.
                key={JSON.stringify(open)}
                path={path}
                test={open}
                onSaved={() => mutate()}
                trigger={
                  <Button variant="outline" size="sm">
                    <Pencil /> Edit
                  </Button>
                }
              />
              <Button
                variant="outline"
                size="sm"
                onClick={() => chooseSamples(path, [open], !open.sample, () => mutate())}
              >
                {open.sample ? <StarOff /> : <Star />} {open.sample ? "Stop using as sample" : "Use as sample"}
              </Button>
              {open.script && <RunDialog tests={[open]} small />}
            </>
          )
        }
      >
        {open && <TestDetails key={open.id} test={open} path={path} onSaved={() => mutate()} />}
      </Drawer>
    </Page>
  );
}

type DetailsProps = { test: TestCase; path: string; onSaved: () => Promise<unknown> };

function TestDetails({ test, path, onSaved }: DetailsProps) {
  const project = useProject();
  return (
    <div className="grid gap-6 text-sm">
      <Text title="Descriptions">{test.description}</Text>
      <List title="Preconditions" items={test.preconditions} />
      <List title="Test Steps" items={test.steps} numbered />
      <List title="Test data" items={test.test_data.map((d) => `${d.name}: ${d.value}`)} />
      <Text title="Expected Result">{test.expected}</Text>
      {project.canEdit ? (
        // Start from the saved text again after a change.
        <ActualResult key={test.actual} test={test} path={path} onSaved={onSaved} />
      ) : (
        <Text title="Actual Result">{test.actual}</Text>
      )}
      {test.script && (
        <div>
          <h3 className="font-medium">{test.script.type === "browser" ? "Browser steps" : "Request"}</h3>
          <pre className="mt-2 overflow-auto rounded-lg border bg-muted/60 p-4 font-mono text-xs leading-relaxed" tabIndex={0}>
            {test.script.type === "browser" ? test.script.lines.join("\n") : JSON.stringify(test.script, null, 2)}
          </pre>
        </div>
      )}
      {test.refs.length > 0 && <p className="text-muted-foreground">Covers {test.refs.join(", ")}</p>}
    </div>
  );
}

function Text({ title, children }: { title: string; children: string }) {
  if (!children) return null;
  return (
    <div>
      <h3 className="font-medium">{title}</h3>
      <p className="mt-1 break-words whitespace-pre-line text-muted-foreground">{children}</p>
    </div>
  );
}

/** For the tester to fill in while running the test. */
function ActualResult({ test, path, onSaved }: DetailsProps) {
  const [actual, setActual] = useState(test.actual);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api(`${path}/${test.id}`, "PUT", { ...test, actual });
      await onSaved();
      toast.success(`TC-${test.number} saved`);
    } catch (e) {
      setError(messageOf(e));
    }
    setBusy(false);
  }

  return (
    <form onSubmit={save} className="grid gap-2">
      <Field label="Actual Result">
        {(id) => (
          <Textarea
            id={id}
            rows={3}
            maxLength={10_000}
            placeholder="What you saw when you ran the test"
            value={actual}
            onChange={(e) => setActual(e.target.value)}
          />
        )}
      </Field>
      <FormError>{error}</FormError>
      {actual !== test.actual && (
        <Button size="sm" busy={busy} className="justify-self-end">
          Save result
        </Button>
      )}
    </form>
  );
}

function List({ title, items, numbered }: { title: string; items: string[]; numbered?: boolean }) {
  if (!items.length) return null;
  const Tag = numbered ? "ol" : "ul";
  return (
    <div>
      <h3 className="font-medium">{title}</h3>
      <Tag className={cn("mt-1 grid gap-1 pl-5 text-muted-foreground", numbered ? "list-decimal" : "list-disc")}>
        {items.map((item, n) => (
          <li key={n} className="break-words">
            {item}
          </li>
        ))}
      </Tag>
    </div>
  );
}

function GenerationStatus({ generation }: { generation: Generation }) {
  const all = generation.agent === "api_tests" ? API_TEST_STEPS : TEST_CASE_STEPS;
  // Without a model, some steps are left out.
  const labels =
    generation.engine === "rules"
      ? Object.fromEntries(Object.entries(all).filter(([name]) => name !== "extend" && name !== "automate"))
      : all;
  if (isActive(generation.status)) {
    return (
      <Card className="mb-6 p-5">
        <AgentProgress steps={generation.steps} labels={labels} title="Writing tests" />
      </Card>
    );
  }
  return <LatestGeneration key={generation.id} generation={generation} labels={all} />;
}

/** What the last generation gave. Closing it lasts until the next one. */
function LatestGeneration({ generation, labels }: { generation: Generation; labels: Record<string, string> }) {
  const [closed, close] = useStored("qamind:generation-seen", "", { raw: true });
  const result = generation.result;
  if (closed === generation.id) return null;
  return (
    <Card aria-label="Latest generation" className="relative mb-6 p-5 pr-14 text-sm">
      <FormError>{generation.error}</FormError>
      {result && (
        <>
          <p>
            {result.created
              ? `The last time, ${plural(result.created, "test")} ${result.created === 1 ? "was" : "were"} added. QAMind can run ${result.automated} of them.`
              : "The last time, nothing new was found."}
            {result.known > 0 && ` ${plural(result.known, "test")} you already had ${result.known === 1 ? "was" : "were"} left out.`}
            {!!result.samples && ` They follow ${plural(result.samples, "sample")}.`}
          </p>
          {result.notes.length > 0 && (
            <ul className="mt-1 list-disc pl-5 text-muted-foreground">
              {result.notes.map((note) => (
                <li key={note}>{note}</li>
              ))}
            </ul>
          )}
        </>
      )}
      <AgentLog steps={generation.steps} engine={generation.engine} labels={labels} className="mt-3 border-t-0 pt-0" />
      <Button
        variant="ghost"
        size="icon-sm"
        aria-label="Hide this message"
        className="absolute top-3 right-3"
        onClick={() => close(generation.id)}
      >
        <X />
      </Button>
    </Card>
  );
}

function GenerateDialog({
  path,
  busy,
  samples,
  onStarted,
}: {
  path: string;
  busy: boolean;
  samples: TestCase[];
  onStarted: () => Promise<unknown>;
}) {
  const project = useProject();
  const documents = useApi<Doc[]>(`${project.path}/documents`).data?.filter((d) => d.status === "ready") ?? [];
  const designs =
    useApi<DesignListed[]>(`${project.path}/designs`).data?.filter((d) => d.status === "ready") ?? [];
  const descriptions = documents.filter((d) => d.kind === "api_spec");
  const others = documents.filter((d) => d.kind !== "api_spec");
  const empty = !documents.length && !designs.length;

  async function submit(form: FormData) {
    const [type, id] = String(form.get("source")).split(":");
    await api(`${path}/generate`, "POST", { [type]: id });
    await onStarted();
  }

  const group = (label: string, type: string, items: { id: string; title: string }[]): OptionGroup => ({
    label,
    options: items.map((i) => ({ value: `${type}:${i.id}`, label: i.title })),
  });
  const groups = [
    group("API specifications", "document_id", descriptions),
    group("Documents", "document_id", others),
    group("Designs", "design_id", designs),
  ].filter((g) => g.options.length);

  return (
    <FormDialog
      trigger={
        <Button busy={busy}>
          {!busy && <Sparkles />} {busy ? "Writing tests…" : "Generate tests"}
        </Button>
      }
      title="Generate tests"
      description="API descriptions give API tests. Other documents and designs give test cases, and browser tests where an AI model can write them."
      action="Generate"
      onSubmit={submit}
    >
      <Field
        label="Write tests from"
        hint={
          empty
            ? "Add a document or a design first. For API tests, add an OpenAPI, Swagger or Postman file as “API specification”."
            : undefined
        }
      >
        {(id) => (
          <Select
            // The lists arrive one after the other. Choose the first one of all once they are here.
            key={groups[0]?.options[0].value}
            id={id}
            name="source"
            required
            disabled={empty}
            placeholder="Nothing to choose from"
            defaultValue={groups[0]?.options[0].value}
            options={groups}
          />
        )}
      </Field>
      <p className="text-sm text-muted-foreground">
        {samples.length
          ? `New test cases follow your ${plural(samples.length, "sample")}: ${samples.map((t) => `TC-${t.number}`).join(", ")}. API tests keep their own format.`
          : "There are no samples yet, so QAMind writes in its own style. To get test cases in yours, add a sample first."}
      </p>
    </FormDialog>
  );
}

function RunDialog({ tests, small }: { tests: TestCase[]; small?: boolean }) {
  const project = useProject();
  const router = useRouter();
  const automated = tests.filter((t) => t.script);
  const changing = automated.filter((t) => t.changes_data).length;
  const manual = tests.length - automated.length;

  async function submit(form: FormData) {
    const run = await api<Run>(`${project.path}/runs`, "POST", {
      ids: automated.map((t) => t.id),
      include_changes: form.has("include_changes"),
      retries: Number(form.get("retries")),
      parallel: Number(form.get("parallel")),
    });
    router.push(`${project.path}/runs/${run.id}`);
  }

  return (
    <FormDialog
      trigger={
        <Button size={small ? "sm" : "default"} disabled={!automated.length}>
          <Play /> Run {automated.length > 0 && plural(automated.length, "test")}
        </Button>
      }
      title={`Run ${plural(automated.length, "test")}`}
      description={manual ? `${plural(manual, "manual test")} can't run here and will be left out.` : undefined}
      action="Start run"
      onSubmit={submit}
    >
      {changing > 0 && (
        <label className="flex items-start gap-3 text-sm">
          <Checkbox name="include_changes" className="mt-0.5" />
          <span>
            Include the {plural(changing, "test")} that {changing === 1 ? "changes" : "change"} data
            <span className="block text-muted-foreground">
              They create, change or delete things. Never do this against an application that customers use.
            </span>
          </span>
        </label>
      )}
      <Field label="When a test fails">
        {(id) => (
          <Select
            id={id}
            name="retries"
            defaultValue="1"
            options={[
              { value: "0", label: "Don’t try again" },
              { value: "1", label: "Try once more" },
              { value: "2", label: "Try twice more" },
            ]}
          />
        )}
      </Field>
      <Field label="Tests at the same time" hint="Each browser needs about 500 MB of memory.">
        {(id) => (
          <Select
            id={id}
            name="parallel"
            defaultValue="2"
            options={["1", "2", "3", "4"].map((n) => ({ value: n, label: n }))}
          />
        )}
      </Field>
    </FormDialog>
  );
}

const FORMATS: { id: string; name: string; use: string; kind?: Kind }[] = [
  { id: "csv", name: "Spreadsheet (CSV)", use: "All test cases in seven columns, for Excel or a test management tool" },
  { id: "playwright", name: "Playwright", use: "Browser tests in Python", kind: "browser" },
  { id: "pytest", name: "Pytest", use: "API tests in Python", kind: "api" },
  { id: "rest-assured", name: "REST Assured", use: "API tests in Java", kind: "api" },
  { id: "postman", name: "Postman", use: "API tests as a collection", kind: "api" },
  { id: "karate", name: "Karate", use: "API tests as a feature file", kind: "api" },
];

function ExportDialog({ path, tests, all }: { path: string; tests: TestCase[]; all: boolean }) {
  const [open, setOpen] = useState(false);
  const query = all ? "" : `?numbers=${tests.map((t) => t.number).join(",")}`;
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="ghost" disabled={!tests.length}>
          <Download /> Export
        </Button>
      </DialogTrigger>
      <DialogContent title={`Export ${plural(tests.length, "test")}`}>
        <ul className="divide-y">
          {FORMATS.map((f) => {
            const count = f.kind ? tests.filter((t) => kindOf(t) === f.kind).length : tests.length;
            return (
              <li key={f.id} className="flex items-center justify-between gap-4 py-3">
                <div>
                  <p className="font-medium">{f.name}</p>
                  <p className="text-sm text-muted-foreground">
                    {f.use}, {count ? plural(count, "test") : "none here"}
                  </p>
                </div>
                {count > 0 && (
                  <Button variant="outline" size="sm" asChild>
                    <a
                      href={`/api${path}/export/${f.id}${query}`}
                      aria-label={`Download ${f.name}`}
                      onClick={() => setOpen(false)}
                    >
                      Download
                    </a>
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      </DialogContent>
    </Dialog>
  );
}
