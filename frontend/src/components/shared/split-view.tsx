"use client";

import { useState } from "react";
import { cn } from "@/lib/utils";
import { Segmented } from "../ui/segmented";

export type Side = "source" | "result";

/** Which side a phone shows. Wide screens show both. */
export function useSide(start: Side) {
  return useState<Side>(start);
}

/** The thing being reviewed next to what was found in it. Each side scrolls by itself. */
export function SplitView({
  title,
  description,
  actions,
  side,
  onSide,
  source,
  result,
}: {
  title: string;
  description: React.ReactNode;
  actions: React.ReactNode;
  side: Side;
  onSide: (side: Side) => void;
  source: { label: string; short: string; content: React.ReactNode; className?: string };
  result: { label: string; short: string; content: React.ReactNode };
}) {
  return (
    <main id="content" className="flex flex-1 flex-col lg:h-[calc(100dvh-3.5rem)] lg:flex-none">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-4 sm:px-6">
        <div className="min-w-0">
          <h1 className="text-xl font-semibold tracking-tight break-words">{title}</h1>
          <div className="text-sm text-muted-foreground">{description}</div>
        </div>
        <div className="flex flex-wrap items-center gap-2">{actions}</div>
      </div>
      <div className="glass sticky top-14 z-20 border-b px-4 py-2 lg:hidden">
        <Segmented
          label="Show"
          className="flex"
          value={side}
          onChange={onSide}
          options={[
            { value: "result", label: result.short },
            { value: "source", label: source.short },
          ]}
        />
      </div>
      <div className="min-h-0 flex-1 lg:grid lg:grid-cols-2">
        <section
          tabIndex={0}
          aria-label={source.label}
          className={cn("relative overflow-y-auto px-4 py-6 sm:px-8 lg:border-r", source.className, side !== "source" && "max-lg:hidden")}
        >
          {source.content}
        </section>
        <section
          tabIndex={0}
          aria-label={result.label}
          className={cn("relative overflow-y-auto px-4 py-6 sm:px-6", side !== "result" && "max-lg:hidden")}
        >
          {result.content}
        </section>
      </div>
    </main>
  );
}

/** Buttons for the sections of a review, each with the number of things in it. */
export function SectionPicker<T extends string>({
  groups,
  count,
  value,
  onChange,
}: {
  groups: { label: string; sections: [T, string][] }[];
  count: (section: T) => number;
  value: T;
  onChange: (section: T) => void;
}) {
  return (
    <div className="mt-6 grid gap-3">
      {groups.map((group) => (
        <div key={group.label} role="group" aria-label={group.label}>
          <p className="mb-1.5 text-xs font-medium text-muted-foreground">{group.label}</p>
          <div className="flex flex-wrap gap-1.5">
            {group.sections.map(([name, label]) => (
              <button
                key={name}
                aria-pressed={value === name}
                onClick={() => onChange(name)}
                className={cn(
                  "inline-flex min-h-9 items-center gap-2 rounded-full border bg-card pr-1.5 pl-3.5 text-sm transition-[background-color,border-color,color,transform] hover:border-input active:scale-[0.97]",
                  value === name && "border-primary bg-primary text-primary-foreground hover:border-primary",
                )}
              >
                {label}
                <span
                  className={cn(
                    "min-w-6 rounded-full bg-muted px-1.5 py-0.5 text-center text-xs text-muted-foreground",
                    value === name && "bg-primary-foreground/15 text-primary-foreground",
                  )}
                >
                  {count(name)}
                </span>
              </button>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
