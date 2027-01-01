"use client";

import Link from "next/link";
import type { Item, Report, Section } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Judge } from "./judge";

const GROUPS: { label: string; sections: [Section, string][] }[] = [
  {
    label: "To resolve",
    sections: [
      ["ambiguities", "Ambiguities"],
      ["missing", "Missing requirements"],
      ["criteria", "Missing criteria"],
      ["risks", "Risks"],
      ["improvements", "Improvements"],
    ],
  },
  {
    label: "Extracted",
    sections: [
      ["requirements", "Requirements"],
      ["rules", "Business rules"],
      ["actors", "Actors"],
      ["checklist", "Checklist"],
    ],
  },
];

export const RANK = { high: 0, medium: 1, low: 2 };
export const SEVERITY = { high: "text-high", medium: "text-medium", low: "text-low" };

export function firstSection(items: Item[]): Section {
  const order = GROUPS.flatMap((g) => g.sections.map(([s]) => s));
  return order.find((s) => items.some((i) => i.section === s)) ?? "ambiguities";
}

export function Findings({
  report,
  engine,
  section,
  onSection,
  selected,
  onSelect,
  projectPath,
}: {
  report: Report;
  engine: string;
  section: Section;
  onSection: (section: Section) => void;
  selected: string | null;
  onSelect: (id: string) => void;
  projectPath: string;
}) {
  const shown = report.items
    .filter((i) => i.section === section)
    .sort((a, b) => (a.severity && b.severity ? RANK[a.severity] - RANK[b.severity] : 0));
  const related = [...new Map(report.sources.map((s) => [s.document_id, s])).values()];

  return (
    <div>
      {engine === "rules" && (
        <p className="mb-5 rounded-md border border-input bg-card px-4 py-3 text-sm">
          These findings come from fixed rules. They catch wording problems and common omissions in English text, but they
          don&apos;t understand your product. Add an AI model key on the server for a full analysis.
        </p>
      )}
      <p className="max-w-prose">{report.summary}</p>
      {related.length > 0 && (
        <p className="mt-2 text-sm text-muted-foreground">
          Related documents found:{" "}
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

      <div className="mt-6 grid gap-3">
        {GROUPS.map((group) => (
          <div key={group.label} role="group" aria-label={group.label}>
            <p className="mb-1.5 text-sm text-muted-foreground">{group.label}</p>
            <div className="flex flex-wrap gap-1.5">
              {group.sections.map(([name, label]) => {
                const count = report.items.filter((i) => i.section === name).length;
                return (
                  <button
                    key={name}
                    aria-pressed={section === name}
                    onClick={() => onSection(name)}
                    className={cn(
                      "min-h-9 rounded-md border bg-card px-3 text-sm hover:bg-muted",
                      section === name && "border-primary bg-primary text-primary-foreground hover:bg-primary",
                    )}
                  >
                    {label} <span className="tabular-nums opacity-75">{count}</span>
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </div>

      <ul className="mt-5 divide-y border-y">
        {shown.length === 0 && <li className="py-4 text-muted-foreground">Nothing found here.</li>}
        {shown.map((item) => (
          <Finding key={item.id} item={item} selected={item.id === selected} onSelect={() => onSelect(item.id)} />
        ))}
      </ul>
    </div>
  );
}

function Finding({ item, selected, onSelect }: { item: Item; selected: boolean; onSelect: () => void }) {
  const located = item.start !== null;
  return (
    <li id={`finding-${item.id}`} className={cn("scroll-my-4 px-3 py-4", selected && "bg-card")}>
      <div className="flex flex-wrap items-baseline gap-x-3 text-sm">
        <span className="font-mono text-muted-foreground">{item.id}</span>
        {item.severity && <span className={cn("font-medium capitalize", SEVERITY[item.severity])}>{item.severity}</span>}
        {item.refs.length > 0 && item.section !== "requirements" && (
          <span className="text-muted-foreground">about {item.refs.join(", ")}</span>
        )}
      </div>
      <h3 className="mt-1 font-medium">{item.title}</h3>
      {item.detail && item.detail !== item.title && <p className="mt-1 max-w-prose text-sm">{item.detail}</p>}
      {item.question && (
        <p className="mt-2 max-w-prose text-sm">
          <span className="text-muted-foreground">Ask: </span>
          {item.question}
        </p>
      )}
      {item.points.length > 0 && (
        <ul className="mt-2 max-w-prose list-disc space-y-1 pl-5 text-sm">
          {item.points.map((p, n) => (
            <li key={n}>{p}</li>
          ))}
        </ul>
      )}
      {item.suggestion && (
        <p className="mt-2 max-w-prose rounded-md bg-muted px-3 py-2 text-sm">
          <span className="text-muted-foreground">Suggested wording: </span>
          {item.suggestion}
        </p>
      )}
      {item.section !== "requirements" && item.section !== "actors" && (
        <Judge agent="requirements" subject={`${item.title}. ${item.detail}`} />
      )}
      {located ? (
        <button
          onClick={onSelect}
          aria-pressed={selected}
          className="mt-2 min-h-8 text-sm text-primary underline underline-offset-4"
        >
          Show in document
        </button>
      ) : (
        item.quote && (
          <p className="mt-2 text-sm text-medium">
            The model quoted “{item.quote}”, but the document doesn&apos;t contain it. Check this one yourself.
          </p>
        )
      )}
    </li>
  );
}
