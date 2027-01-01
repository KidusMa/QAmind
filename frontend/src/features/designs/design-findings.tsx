"use client";

import { Check, Minus, X } from "lucide-react";
import Link from "next/link";
import type { DesignItem, DesignReport, DesignSection } from "@/lib/api";
import { cn, plural } from "@/lib/utils";
import { Ring } from "@/components/charts/small";
import { RulesNote } from "@/components/shared/agent-steps";
import { Judge } from "@/components/shared/judge";
import { SectionPicker } from "@/components/shared/split-view";
import { Badge, type Tone } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { SeverityLabel } from "@/features/bugs/bug-labels";

export const VERDICTS = { ready: "Ready to build", needs_work: "Needs work", not_ready: "Not ready" };
export const VERDICT_TONES = { ready: "good", needs_work: "warning", not_ready: "bad" } as const satisfies Record<string, Tone>;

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
        <RulesNote>
          Contrast, sizes and spacing are measured, but nothing has looked at the pictures. Missing states are guessed from
          names and English words. Add an AI model key on the server for a full review.
        </RulesNote>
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

      <SectionPicker
        groups={GROUPS}
        count={(name) => report.items.filter((i) => i.section === name).length}
        value={section}
        onChange={onSection}
      />

      <ul className="mt-5 grid gap-3" key={section}>
        {shown.length === 0 && <li className="py-4 text-muted-foreground">Nothing found here.</li>}
        {shown.map((item, n) => (
          <Finding
            key={item.id}
            index={n}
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
  const tone = VERDICT_TONES[score.verdict];
  return (
    <Card aria-label="Design readiness" className="flex flex-wrap items-center gap-x-8 gap-y-5 p-5">
      <Ring value={score.total} tone={tone} size={120} label={`${score.total} of 100 points`}>
        <p className="text-3xl font-semibold tracking-tight">{score.total}</p>
        <p className="text-xs text-muted-foreground">of 100</p>
      </Ring>
      <div className="min-w-60 flex-1">
        <p className="flex items-center justify-between gap-3">
          <span className="font-semibold tracking-tight">Design readiness</span>
          <Badge tone={tone}>{VERDICTS[score.verdict]}</Badge>
        </p>
        <dl className="mt-3 grid gap-2.5 text-sm">
          {score.categories.map((c) => (
            <div key={c.section} className="grid grid-cols-[6.5rem_1fr_auto] items-center gap-3">
              <dt>{c.section === "missing" ? "Completeness" : LABELS[c.section]}</dt>
              <dd className="contents">
                <Progress value={c.score ?? 0} />
                <span className={cn("min-w-6 text-right", c.score === null && "text-muted-foreground")}>
                  {c.score ?? "Not reviewed"}
                </span>
              </dd>
            </div>
          ))}
        </dl>
      </div>
    </Card>
  );
}

function Finding({
  item,
  index,
  engine,
  selected,
  onSelect,
}: {
  item: DesignItem;
  index: number;
  engine: string;
  selected: boolean;
  onSelect: (screen: number) => void;
}) {
  const perScreen = new Map<number, number>();
  for (const p of item.places) perScreen.set(p.screen, (perScreen.get(p.screen) ?? 0) + 1);
  const judged = item.severity && !item.measured && engine !== "rules";
  return (
    <li id={`finding-${item.id}`} className={cn("scroll-my-4 animate-rise rounded-xl border bg-card p-4 shadow-card transition-[border-color,box-shadow] stagger", selected && "border-marker ring-3 ring-marker/50 dark:border-marker/70 dark:ring-marker/20")}
      style={{ "--i": index } as React.CSSProperties}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
        <span className="font-mono text-muted-foreground">{item.id}</span>
        {item.severity && <SeverityLabel severity={item.severity} />}
        {item.section === "tests" && <span className="text-muted-foreground capitalize">{item.category}</span>}
        {item.measured && <Badge tone="good">Measured</Badge>}
        {judged && <Badge>AI judgement</Badge>}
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
