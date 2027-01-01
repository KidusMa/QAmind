"use client";

import { Download, Pencil, Play, Plus, Sparkles, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AgentLog, AgentProgress, API_TEST_STEPS, TEST_CASE_STEPS } from "@/components/agent-steps";
import { Confirm } from "@/components/confirm";
import { FormDialog } from "@/components/form-dialog";
import { useProject } from "@/components/project-frame";
import { TestDialog } from "@/components/test-dialog";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTrigger } from "@/components/ui/dialog";
import { Field, FormError, Input, Select } from "@/components/ui/field";
import {
  api,
  CATEGORIES,
  isActive,
  useApi,
  type Category,
  type DesignListed,
  type Doc,
  type Generation,
  type Run,
  type TestCase,
} from "@/lib/api";
import { plural } from "@/lib/utils";

type Kind = "browser" | "api" | "manual";
const KIND_NAMES: Record<Kind, string> = { browser: "Browser", api: "API", manual: "Manual" };
const kindOf = (test: TestCase): Kind => test.script?.type ?? "manual";

export default function TestsPage() {
  const project = useProject();
  const path = `${project.path}/tests`;
  const { data: tests, error, mutate } = useApi<TestCase[]>(path);
  const { data: generation, mutate: reloadGeneration } = useApi<Generation | null>(`${path}/generations/latest`, {
    refreshInterval: (latest) => (isActive(latest?.status) ? 1000 : 0),
    onSuccess: (latest) => {
      if (latest && !isActive(latest.status)) mutate();
    },
  });
  const [kind, setKind] = useState<Kind | "">("");
  const [category, setCategory] = useState<Category | "">("");
  const [search, setSearch] = useState("");
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());

  const words = search.trim().toLowerCase();
  const shown = (tests ?? []).filter(
    (t) =>
      (!kind || kindOf(t) === kind) &&
      (!category || t.category === category) &&
      (!words || `tc-${t.number} ${t.title}`.toLowerCase().includes(words)),
  );
  const selected = shown.filter((t) => picked.has(t.id));
  const chosen = selected.length ? selected : shown;
  const running = isActive(generation?.status);

  function pick(ids: string[], on: boolean) {
    const next = new Set(picked);
    for (const id of ids) {
      if (on) next.add(id);
      else next.delete(id);
    }
    setPicked(next);
  }

  return (
    <main className="mx-auto w-full max-w-5xl px-4 py-8 sm:px-6">
      <h1 className="text-2xl font-semibold tracking-tight">Tests</h1>
      <p className="mt-1 max-w-prose text-muted-foreground">
        QAMind writes them from your documents, designs and API descriptions. You can change every one.
      </p>
      {project.canEdit && (
        <div className="mt-6 flex flex-wrap gap-3">
          <GenerateDialog path={path} disabled={running} onStarted={() => reloadGeneration()} />
          <TestDialog
            path={path}
            onSaved={() => mutate()}
            trigger={
              <Button variant="outline">
                <Plus /> New test
              </Button>
            }
          />
        </div>
      )}
      <FormError>{error?.message}</FormError>
      {generation && <GenerationStatus generation={generation} />}

      {tests?.length === 0 && !running && <p className="mt-6 text-muted-foreground">No tests yet.</p>}
      {!!tests?.length && (
        <>
          <div className="mt-8 grid gap-3 sm:grid-cols-[1fr_11rem_11rem]">
            <Input
              type="search"
              aria-label="Search tests"
              placeholder="Search by title or number"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <Select aria-label="Type" value={kind} onChange={(e) => setKind(e.target.value as Kind | "")}>
              <option value="">All types</option>
              {Object.entries(KIND_NAMES).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
            <Select
              aria-label="Category"
              value={category}
              onChange={(e) => setCategory(e.target.value as Category | "")}
            >
              <option value="">All categories</option>
              {Object.entries(CATEGORIES).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          </div>
          <div className="mt-4 rounded-lg border bg-card">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b px-5 py-2">
              <label className="mr-auto flex items-center gap-3 text-sm">
                <input
                  type="checkbox"
                  className="size-4 accent-primary"
                  checked={shown.length > 0 && selected.length === shown.length}
                  onChange={(e) =>
                    pick(
                      shown.map((t) => t.id),
                      e.target.checked,
                    )
                  }
                />
                {selected.length ? `${selected.length} of ${shown.length} selected` : plural(shown.length, "test")}
              </label>
              <ExportDialog path={path} tests={chosen} all={chosen.length === tests.length} />
              {project.canEdit && (
                <>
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
            {shown.length === 0 && <p className="px-5 py-4 text-muted-foreground">No test matches these filters.</p>}
            <ul className="divide-y">
              {shown.map((t) => (
                <li key={t.id} className="flex items-start gap-3 px-5 py-3">
                  <input
                    type="checkbox"
                    aria-label={`Select TC-${t.number}`}
                    className="mt-1 size-4 accent-primary"
                    checked={picked.has(t.id)}
                    onChange={(e) => pick([t.id], e.target.checked)}
                  />
                  <TestRow test={t} />
                  {project.canEdit && (
                    <TestDialog
                      // Start from the saved values again after a change.
                      key={JSON.stringify(t)}
                      path={path}
                      test={t}
                      onSaved={() => mutate()}
                      trigger={
                        <Button variant="ghost" size="icon" aria-label={`Edit TC-${t.number}`}>
                          <Pencil />
                        </Button>
                      }
                    />
                  )}
                </li>
              ))}
            </ul>
          </div>
        </>
      )}
    </main>
  );
}

function TestRow({ test }: { test: TestCase }) {
  return (
    <details className="min-w-0 flex-1">
      <summary className="cursor-pointer">
        <span className="font-medium break-words">{test.title}</span>
        <span className="block text-sm text-muted-foreground">
          TC-{test.number}, {CATEGORIES[test.category].toLowerCase()}, {test.priority} priority,{" "}
          {KIND_NAMES[kindOf(test)]}
          {test.changes_data && ", changes data"}
        </span>
      </summary>
      <div className="mt-3 grid gap-3 text-sm">
        <List title="Preconditions" items={test.preconditions} />
        <List title="Steps" items={test.steps} numbered />
        <List title="Test data" items={test.test_data.map((d) => `${d.name}: ${d.value}`)} />
        {test.expected && (
          <div>
            <h3 className="font-medium">Expected result</h3>
            <p className="break-words whitespace-pre-line">{test.expected}</p>
          </div>
        )}
        {test.script && (
          <div>
            <h3 className="font-medium">{test.script.type === "browser" ? "Browser steps" : "Request"}</h3>
            <pre className="mt-1 max-h-96 overflow-auto rounded-md bg-muted p-3 font-mono text-xs leading-relaxed">
              {test.script.type === "browser" ? test.script.lines.join("\n") : JSON.stringify(test.script, null, 2)}
            </pre>
          </div>
        )}
        {test.refs.length > 0 && <p className="text-muted-foreground">Covers {test.refs.join(", ")}</p>}
      </div>
    </details>
  );
}

function List({ title, items, numbered }: { title: string; items: string[]; numbered?: boolean }) {
  if (!items.length) return null;
  const Tag = numbered ? "ol" : "ul";
  return (
    <div>
      <h3 className="font-medium">{title}</h3>
      <Tag className={numbered ? "list-decimal pl-5" : "list-disc pl-5"}>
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
      <section className="mt-6 rounded-lg border bg-card p-5">
        <AgentProgress steps={generation.steps} labels={labels} title="Writing tests" />
      </section>
    );
  }
  const result = generation.result;
  return (
    <section aria-label="Latest generation" className="mt-6 text-sm">
      <FormError>{generation.error}</FormError>
      {result && (
        <>
          <p>
            {result.created
              ? `The last time, ${plural(result.created, "test")} ${result.created === 1 ? "was" : "were"} added. QAMind can run ${result.automated} of them.`
              : "The last time, nothing new was found."}
            {result.known > 0 && ` ${plural(result.known, "test")} you already had ${result.known === 1 ? "was" : "were"} left out.`}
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
      <div className="[&_details]:mt-3 [&_details]:border-t-0 [&_details]:pt-0">
        <AgentLog steps={generation.steps} engine={generation.engine} labels={all} />
      </div>
    </section>
  );
}

function GenerateDialog({
  path,
  disabled,
  onStarted,
}: {
  path: string;
  disabled: boolean;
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

  const group = (label: string, type: string, items: { id: string; title: string }[]) =>
    items.length > 0 && (
      <optgroup label={label}>
        {items.map((i) => (
          <option key={i.id} value={`${type}:${i.id}`}>
            {i.title}
          </option>
        ))}
      </optgroup>
    );

  return (
    <FormDialog
      trigger={
        <Button disabled={disabled}>
          <Sparkles /> {disabled ? "Writing tests…" : "Generate tests"}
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
          <Select id={id} name="source" required disabled={empty}>
            {group("API specifications", "document_id", descriptions)}
            {group("Documents", "document_id", others)}
            {group("Designs", "design_id", designs)}
          </Select>
        )}
      </Field>
    </FormDialog>
  );
}

function RunDialog({ tests }: { tests: TestCase[] }) {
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
        <Button disabled={!automated.length}>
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
          <input type="checkbox" name="include_changes" className="mt-0.5 size-4 accent-primary" />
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
          <Select id={id} name="retries" defaultValue="1">
            <option value="0">Don’t try again</option>
            <option value="1">Try once more</option>
            <option value="2">Try twice more</option>
          </Select>
        )}
      </Field>
      <Field label="Tests at the same time" hint="Each browser needs about 500 MB of memory.">
        {(id) => (
          <Select id={id} name="parallel" defaultValue="2">
            {[1, 2, 3, 4].map((n) => (
              <option key={n}>{n}</option>
            ))}
          </Select>
        )}
      </Field>
    </FormDialog>
  );
}

const FORMATS: { id: string; name: string; use: string; kind?: Kind }[] = [
  { id: "csv", name: "Spreadsheet (CSV)", use: "All test cases, for Excel or a test management tool" },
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
