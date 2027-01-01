import { Check, LoaderCircle, Minus, X } from "lucide-react";
import type { Step } from "@/lib/api";

export const REQUIREMENT_STEPS = {
  extract: "Read the document",
  gather_context: "Look up related documents",
  review: "Review for gaps and risks",
  assemble: "Link findings to the text",
};

export const DESIGN_STEPS = {
  measure: "Measure contrast, sizes and spacing",
  gather_context: "Look up related requirements",
  look: "Look at the screens",
  conclude: "Find missing states and write tests",
  assemble: "Work out the readiness score",
};

export const TEST_CASE_STEPS = {
  gather_context: "Look up related documents",
  write: "Write test cases",
  automate: "Turn them into browser steps",
  assemble: "Check them and leave out repeats",
};

export const API_TEST_STEPS = {
  read_api: "Read the API description",
  gather_context: "Look up related requirements",
  extend: "Think of tests the description doesn't show",
  assemble: "Check them and leave out repeats",
};

export const FAILURE_STEPS = {
  gather_context: "Put failures with one cause together",
  investigate: "Find the cause of each",
  report: "Write bug reports",
  compare: "Look for duplicates",
};

export const REGRESSION_STEPS = {
  read_change: "Read the change",
  gather_context: "Look up related requirements",
  impact: "Work out what it can break",
  prioritize: "Choose and order the tests",
};

const FACTS: Record<string, string> = {
  requirements: "requirements",
  rules: "business rules",
  passages: "related passages",
  input_tokens: "tokens read",
  output_tokens: "tokens written",
  files: "files",
  lines: "changed lines",
  chosen: "tests chosen",
  layers: "layers",
  texts: "texts measured",
  problems: "problems",
  screens: "screens",
  score: "points",
  operations: "operations",
  failures: "failures",
  groups: "causes to find",
  bugs: "bug reports",
  duplicates: "probable duplicates",
  cases: "test cases",
  automated: "automated",
  quotes: "quotes",
  quotes_found: "found in the text",
};

export function AgentProgress({
  steps,
  labels,
  title = "Analyzing",
}: {
  steps: Step[];
  labels: Record<string, string>;
  title?: string;
}) {
  return (
    <div role="status">
      <h2 className="text-lg font-semibold">{title}</h2>
      <p className="mt-1 text-sm text-muted-foreground">You can leave this page. The work carries on.</p>
      <ol className="mt-4 grid gap-3">
        {Object.entries(labels).map(([name, label]) => {
          const status = steps.findLast((s) => s.name === name)?.status;
          return (
            <li key={name} className="flex items-center gap-3">
              {status === "ready" ? (
                <Check className="size-4 text-primary" aria-label="Done" />
              ) : status === "running" ? (
                <LoaderCircle className="size-4 animate-spin text-primary" aria-label="In progress" />
              ) : status === "failed" ? (
                <X className="size-4 text-destructive" aria-label="Failed, will be tried again" />
              ) : (
                <Minus className="size-4 text-muted-foreground" aria-label="Waiting" />
              )}
              <span className={status ? "" : "text-muted-foreground"}>{label}</span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

export function AgentLog({
  steps,
  engine,
  labels,
}: {
  steps: Step[];
  engine: string;
  labels: Record<string, string>;
}) {
  return (
    <details className="mt-8 border-t pt-4 text-sm">
      <summary className="cursor-pointer font-medium">Agent log</summary>
      <p className="mt-2 text-muted-foreground">
        {engine === "rules" ? "Fixed rules, no AI model" : `Model: ${engine}`}
      </p>
      <ul className="mt-2 grid gap-1">
        {steps.map((s, n) => {
          const seconds = s.finished_at
            ? (new Date(s.finished_at).getTime() - new Date(s.started_at).getTime()) / 1000
            : null;
          const facts = Object.entries(s.detail).flatMap(([k, v]) =>
            FACTS[k] ? [`${v.toLocaleString()} ${FACTS[k]}`] : [],
          );
          return (
            <li key={n} className="flex flex-wrap justify-between gap-x-4">
              <span>
                {labels[s.name] ?? s.name}
                {s.status === "failed" && <span className="text-destructive"> (failed)</span>}
                {facts.length > 0 && <span className="text-muted-foreground">: {facts.join(", ")}</span>}
              </span>
              <span className="text-muted-foreground tabular-nums">{seconds !== null && `${seconds.toFixed(1)} s`}</span>
            </li>
          );
        })}
      </ul>
    </details>
  );
}
