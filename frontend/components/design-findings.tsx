"use client";

import { Check, Minus, X } from "lucide-react";
import Link from "next/link";
import type { DesignItem, DesignReport, DesignSection } from "@/lib/api";
import { cn, plural } from "@/lib/utils";
import { SEVERITY } from "./findings";
import { Judge } from "./judge";

export const VERDICTS = { ready: "Ready to build", needs_work: "Needs work", not_ready: "Not ready" };
const VERDICT_COLOR = { ready: "text-primary", needs_work: "text-medium", not_ready: "text-high" };

const GROUPS: { label: string; sections: [DesignSection, string][] }[] = [
  {
    label: "To resolve",
    sections: [
      ["accessibility", "Accessibility"],
      ["consistency", "Consistency"],
      ["layout", "Layout"],
      ["missing", "Missing"],
    ],
  },
  {
    label: "To use",
    sections: [
      ["tests", "Test cases"],
      ["checklist", "Checklist"],
    ],
  },
];
const LABELS = Object.fromEntries(GROUPS.flatMap((g) => g.sections));

const STATES: Record<string, string> = {
  loading: "Loading",
  empty: "Empty",
  error: "Error",
  offline: "Offline",
  success: "Success",
  timeout: "Timeout",
  session_expired: "Session expired",
  permission_denied: "Permission denied",
};

export function firstDesignSection(items: DesignItem[]): DesignSection {
  const order = GROUPS.flatMap((g) => g.sections.map(([s]) => s));
  return order.find((s) => items.some((i) => i.section === s)) ?? "accessibility";
}

export function DesignFindings({
  report,
  engine,
  section,
  onSection,
  selected,
  onSelect,
  projectPath,
}: {
  report: DesignReport;
  engine: string;
  section: DesignSection;
  onSection: (section: DesignSection) => void;
  selected: string | null;
  onSelect: (id: string, screen: number) => void;
  projectPath: string;
}) {
  const shown = report.items.filter((i) => i.section === section);
  const related = [...new Map(report.sources.map((s) => [s.document_id, s])).values()];

  return (
    <div>
      {engine === "rules" && (
        <p className="mb-5 rounded-md border border-input bg-card px-4 py-3 text-sm">
          Contrast, sizes and spacing are measured, but nothing has looked at the pictures. Missing states are guessed from
          names and English words. Add an AI model key on the server for a full review.
        </p>
      )}
      <Readiness report={report} />
      <p className="mt-5 max-w-prose">{report.summary}</p>
      {related.length > 0 && (
        <p className="mt-2 text-sm text-muted-foreground">
          Compared with:{" "}
          {related.map((s, n) => (
            <span key={s.document_id}>
              {n > 0 && ", "}
              <Link
                href={`${projectPath}/documents/${s.document_id}?start=${s.start}&end=${s.end}`}
                className="text-primary underline underline-offset-4"
              >
                {s.title}
              </Link>
            </span>
          ))}
        </p>
      )}

      <h2 className="mt-6 text-sm text-muted-foreground">Screen states</h2>
      <ul className="mt-1.5 flex flex-wrap gap-x-5 gap-y-1.5 text-sm">
        {report.states.map(({ state, status }) => (
          <li key={state} className="flex items-center gap-1.5">
            {status === "shown" ? (
              <Check className="size-4 text-primary" aria-label="Shown:" />
            ) : status === "missing" ? (
              <X className="size-4 text-high" aria-label="Missing:" />
            ) : (
              <Minus className="size-4 text-muted-foreground" aria-label="Not reported as needed:" />
            )}
            <span className={status === "not_needed" ? "text-muted-foreground" : ""}>{STATES[state]}</span>
          </li>
        ))}
      </ul>

      <div className="mt-6 flex flex-wrap gap-x-8 gap-y-3">
        {GROUPS.map((group) => (
          <div key={group.label} role="group" aria-label={group.label}>
            <p className="mb-1.5 text-sm text-muted-foreground">{group.label}</p>
            <div className="flex flex-wrap gap-1.5">
              {group.sections.map(([name, label]) => (
                <button
                  key={name}
                  aria-pressed={section === name}
                  onClick={() => onSection(name)}
                  className={cn(
                    "min-h-9 rounded-md border bg-card px-3 text-sm hover:bg-muted",
                    section === name && "border-primary bg-primary text-primary-foreground hover:bg-primary",
                  )}
                >
                  {label}{" "}
                  <span className="tabular-nums opacity-75">{report.items.filter((i) => i.section === name).length}</span>
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>

      <ul className="mt-5 divide-y border-y">
        {shown.length === 0 && <li className="py-4 text-muted-foreground">Nothing found here.</li>}
        {shown.map((item) => (
          <Finding
            key={item.id}
            item={item}
            engine={engine}
            selected={item.id === selected}
            onSelect={(screen) => onSelect(item.id, screen)}
          />
        ))}
      </ul>
      {report.notes.length > 0 && (
        <div className="mt-6 max-w-prose text-sm">
          <h2 className="font-medium">What was not checked</h2>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-muted-foreground">
            {report.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function Readiness({ report: { score } }: { report: DesignReport }) {
  return (
    <section aria-label="Design readiness" className="flex flex-wrap items-center gap-x-8 gap-y-4 rounded-lg border bg-card p-5">
      <div>
        <p className="text-sm text-muted-foreground">Design readiness</p>
        <p className="text-4xl font-semibold tracking-tight tabular-nums">
          {score.total}
          <span className="text-base font-normal tracking-normal text-muted-foreground"> / 100</span>
        </p>
        <p className={cn("font-medium", VERDICT_COLOR[score.verdict])}>{VERDICTS[score.verdict]}</p>
      </div>
      <dl className="grid min-w-60 flex-1 gap-2 text-sm">
        {score.categories.map((c) => (
          <div key={c.section} className="grid grid-cols-[7rem_1fr_6rem] items-center gap-3">
            <dt>{c.section === "missing" ? "Completeness" : LABELS[c.section]}</dt>
            <span aria-hidden className="h-1.5 overflow-hidden rounded-full bg-muted">
              <span className="block h-full rounded-full bg-primary" style={{ width: `${c.score ?? 0}%` }} />
            </span>
            <dd className={c.score === null ? "text-muted-foreground" : "tabular-nums"}>{c.score ?? "Not reviewed"}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function Finding({
  item,
  engine,
  selected,
  onSelect,
}: {
  item: DesignItem;
  engine: string;
  selected: boolean;
  onSelect: (screen: number) => void;
}) {
  const perScreen = new Map<number, number>();
  for (const p of item.places) perScreen.set(p.screen, (perScreen.get(p.screen) ?? 0) + 1);
  const judged = item.severity && !item.measured && engine !== "rules";
  return (
    <li id={`finding-${item.id}`} className={cn("scroll-my-4 px-3 py-4", selected && "bg-card")}>
      <div className="flex flex-wrap items-baseline gap-x-3 text-sm">
        <span className="font-mono text-muted-foreground">{item.id}</span>
        {item.severity && <span className={cn("font-medium capitalize", SEVERITY[item.severity])}>{item.severity}</span>}
        {item.section === "tests" && <span className="text-muted-foreground capitalize">{item.category}</span>}
        {item.measured && <span className="text-muted-foreground">Measured</span>}
        {judged && <span className="text-muted-foreground">AI judgement</span>}
        {item.standard && <span className="text-muted-foreground">{item.standard}</span>}
      </div>
      <h3 className="mt-1 font-medium">{item.title}</h3>
      {item.detail && <p className="mt-1 max-w-prose text-sm">{item.detail}</p>}
      {item.preconditions.length > 0 && (
        <p className="mt-2 max-w-prose text-sm">
          <span className="text-muted-foreground">Before you start: </span>
          {item.preconditions.join(". ")}
        </p>
      )}
      {item.steps.length > 0 && (
        <ol className="mt-2 max-w-prose list-decimal space-y-1 pl-5 text-sm">
          {item.steps.map((s, n) => (
            <li key={n}>{s}</li>
          ))}
        </ol>
      )}
      {item.expected && (
        <p className="mt-2 max-w-prose text-sm">
          <span className="text-muted-foreground">Expected: </span>
          {item.expected}
        </p>
      )}
      {item.suggestion && (
        <p className="mt-2 max-w-prose rounded-md bg-muted px-3 py-2 text-sm">
          <span className="text-muted-foreground">Suggestion: </span>
          {item.suggestion}
        </p>
      )}
      {perScreen.size > 0 && (
        <p className="mt-1 flex flex-wrap gap-x-4 text-sm">
          {[...perScreen].map(([screen, count]) => (
            <button
              key={screen}
              onClick={() => onSelect(screen)}
              className="min-h-8 text-primary underline underline-offset-4"
            >
              Show on screen {screen}
              {count > 1 && ` (${plural(count, "place")})`}
            </button>
          ))}
          {item.place_count > item.places.length && (
            <span className="py-1.5 text-muted-foreground">and {item.place_count - item.places.length} more places</span>
          )}
        </p>
      )}
      {!item.measured && <Judge agent="design_review" subject={`${item.title}. ${item.detail}`} />}
    </li>
  );
}
