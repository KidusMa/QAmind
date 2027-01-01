import { Check, X } from "lucide-react";
import type { Step } from "@/lib/api";
import { cn } from "@/lib/utils";
import { LiveDot } from "../ui/badge";
import { Details } from "../ui/details";
import { Progress } from "../ui/progress";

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

export const PERFORMANCE_STEPS = {
  prepare: "Prepare the requests",
  measure: "Send the traffic and measure",
  analyze: "Find what slows it down",
  advise: "Write recommendations",
};

export const SECURITY_STEPS = {
  read_code: "Read the code",
  find_secrets: "Look for passwords and keys",
  check_packages: "Check the packages",
  review_code: "Review the code",
  probe: "Check the running application",
  assemble: "Sort by OWASP Top 10",
};

export const SIGN_OFF_STEPS = {
  run_tests: "Run the tests",
  run_security: "Scan the security",
  run_performance: "Measure under load",
  collect: "Collect the evidence of every agent",
  decide: "Compare it with the quality gates",
};

export const VISUAL_STEPS = {
  capture: "Open the page at the size of each screen",
  compare: "Match and measure everything on it",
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
  findings: "findings",
  packages: "packages",
  requests: "requests",
  areas: "areas with evidence",
  blockers: "blockers",
  conditions: "conditions",
  things: "texts, boxes and pictures",
  matched: "of them on the page",
};

/** Which part of a long document comes next, in a step that is repeated for each part. */
function nextPart(steps: Step[], name: string) {
  const detail = steps.findLast((s) => s.name === name && s.status === "ready")?.detail;
  return detail?.next_part ? `part ${detail.next_part} of ${detail.parts}` : null;
}

/** What an agent is doing right now, step by step. */
export function AgentProgress({
  steps,
  labels,
  title = "Analyzing",
}: {
  steps: Step[];
  labels: Record<string, string>;
  title?: string;
}) {
  const names = Object.keys(labels);
  const state = (name: string) => {
    const status = steps.findLast((s) => s.name === name)?.status;
    return status === "ready" && nextPart(steps, name) ? "running" : status;
  };
  const done = names.filter((n) => state(n) === "ready").length;
  return (
    <div role="status" className="animate-rise">
      <div className="flex items-center gap-2.5">
        <LiveDot />
        <h2 className="text-lg font-semibold tracking-tight">{title}</h2>
      </div>
      <p className="mt-1 text-sm text-muted-foreground">You can leave this page. The work carries on.</p>
      <Progress value={(100 * (done + 0.4)) / names.length} className="mt-4" />
      <ol className="mt-5 grid">
        {names.map((name, n) => {
          const status = state(name);
          return (
            <li key={name} className="relative flex gap-3 pb-4 last:pb-0">
              {n < names.length - 1 && (
                <span
                  aria-hidden
                  className={cn(
                    "absolute top-6 bottom-0 left-3 w-px -translate-x-1/2 transition-colors",
                    status === "ready" ? "bg-chart-passed" : "bg-border",
                  )}
                />
              )}
              <span
                role="img"
                aria-label={
                  status === "ready"
                    ? "Done"
                    : status === "running"
                      ? "In progress"
                      : status === "failed"
                        ? "Failed, will be tried again"
                        : "Waiting"
                }
                className={cn(
                  "relative grid size-6 shrink-0 place-items-center rounded-full border bg-card transition-colors [&_svg]:size-3.5",
                  status === "ready" && "animate-pop border-chart-passed bg-chart-passed text-white",
                  status === "failed" && "border-destructive text-destructive",
                  status === "running" && "border-chart-passed",
                )}
              >
                {status === "ready" && <Check strokeWidth={3} />}
                {status === "failed" && <X strokeWidth={3} />}
                {status === "running" && (
                  <span className="absolute -inset-px animate-spin rounded-full border-2 border-transparent border-t-chart-passed" />
                )}
              </span>
              <span className={cn("pt-px text-sm leading-6", status === "running" && "font-medium", !status && "text-muted-foreground")}>
                {labels[name]}
                {status === "running" && nextPart(steps, name) && (
                  <span className="font-normal text-muted-foreground">, {nextPart(steps, name)}</span>
                )}
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

/** What an agent did, how long it took, and which model it used. */
export function AgentLog({
  steps,
  engine,
  labels,
  className,
}: {
  steps: Step[];
  engine: string;
  labels: Record<string, string>;
  className?: string;
}) {
  return (
    <Details summary="Agent log" className={cn("mt-8 border-t pt-4 text-sm", className)}>
      <div className="mt-2 pl-6">
        <p className="text-muted-foreground">{engine === "rules" ? "Fixed rules, no AI model" : `Model: ${engine}`}</p>
        <ul className="mt-2 grid gap-1">
          {steps.map((s, n) => {
            const seconds = s.finished_at
              ? (new Date(s.finished_at).getTime() - new Date(s.started_at).getTime()) / 1000
              : null;
            const facts = Object.entries(s.detail).flatMap(([k, v]) =>
              FACTS[k] ? [`${v.toLocaleString()} ${FACTS[k]}`] : [],
            );
            if (s.detail.part) facts.unshift(`part ${s.detail.part} of ${s.detail.parts}`);
            if (s.detail.cut) facts.unshift("too much for one answer, so this part is split again");
            return (
              <li key={n} className="flex flex-wrap justify-between gap-x-4">
                <span>
                  {labels[s.name] ?? s.name}
                  {s.status === "failed" && <span className="text-destructive"> (failed)</span>}
                  {facts.length > 0 && <span className="text-muted-foreground">: {facts.join(", ")}</span>}
                </span>
                <span className="text-muted-foreground">
                  {seconds !== null && `${seconds.toFixed(1)} s`}
                </span>
              </li>
            );
          })}
        </ul>
      </div>
    </Details>
  );
}

/** Says that a result comes from fixed rules and not from an AI model. */
export function RulesNote({ children }: { children: React.ReactNode }) {
  return (
    <p className="mb-5 rounded-lg border bg-muted/50 px-4 py-3 text-sm text-muted-foreground">
      <span className="font-medium text-foreground">Made without an AI model. </span>
      {children}
    </p>
  );
}
