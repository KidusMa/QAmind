"use client";

import { useState } from "react";
import { useProject } from "@/components/layout/project-frame";
import { VISUAL_STEPS } from "@/components/shared/agent-steps";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Segmented } from "@/components/ui/segmented";
import type { PixelBox, VisualFinding, VisualReport } from "@/lib/api";
import { cn } from "@/lib/utils";
import { AssessmentDetail, Findings, SEVERITIES } from "./parts";

const CATEGORIES: Record<string, string> = {
  missing: "Missing",
  extra: "Not in the design",
  text: "Wording",
  typography: "Typography",
  color: "Colour",
  size: "Size",
  spacing: "Spacing",
  alignment: "Alignment",
  shape: "Shape",
  layout: "Layout",
};

export function VisualDetail({ id }: { id: string }) {
  return (
    <AssessmentDetail<VisualReport> id={id} name="Visual comparison" labels={VISUAL_STEPS} working="Comparing the page with the design">
      {(r, a) => <Report r={r} id={id} design={a.settings.design_id ?? ""} />}
    </AssessmentDetail>
  );
}

function Report({ r, id, design }: { r: VisualReport; id: string; design: string }) {
  const project = useProject();
  const [at, setAt] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const screen = r.screens[at];
  const good = r.verdict === "passed";

  function show(key: string) {
    const spots = r.findings.find((f) => f.key === key)?.spots ?? [];
    if (spots.length && !spots.some((s) => s.screen === at)) setAt(spots[0].screen);
    setSelected(key);
    document.getElementById("pictures")?.scrollIntoView({ block: "start" });
  }
  function open(key: string) {
    setSelected(key);
    document.getElementById(`finding-${key}`)?.scrollIntoView({ block: "center" });
  }

  const side = (key: "design" | "page", title: string, source: string | null, height: number) => (
    <figure className="min-w-0">
      <figcaption className="mb-2 text-sm font-medium">{title}</figcaption>
      <Picture
        title={`${title}: ${screen.name}`}
        source={source}
        width={screen.width}
        height={height}
        marks={r.findings.flatMap((finding, n) =>
          finding.spots.flatMap((s) => (s.screen === at && s[key] ? [{ finding, number: n + 1, box: s[key] }] : [])),
        )}
        selected={selected}
        onSelect={open}
      />
    </figure>
  );
  return (
    <>
      <Card aria-label="Result" className="animate-rise p-5">
        <Badge tone={good ? "good" : "bad"}>{good ? "Matches the design" : "Differs from the design"}</Badge>
        <p className="mt-2 max-w-prose">{r.summary}</p>
      </Card>
      <section id="pictures" aria-label="Pictures" className="mt-6 scroll-my-4">
        {r.screens.length > 1 && (
          <Segmented
            label="Screen"
            className="mb-4 max-w-full overflow-x-auto"
            value={String(at)}
            onChange={(v) => setAt(Number(v))}
            options={r.screens.map((s, n) => ({ value: String(n), label: s.name }))}
          />
        )}
        <p className="mb-3 text-sm text-muted-foreground">
          {Math.round(screen.width)} px wide. {screen.found} of {screen.things} texts, boxes and pictures in the design are on the page.
        </p>
        <div className={cn("grid items-start gap-5", screen.width > 700 ? "xl:grid-cols-2" : "max-w-3xl grid-cols-2")}>
          {side("design", "Design", screen.image && `/api${project.path}/designs/${design}/images/${screen.image}`, screen.height)}
          {side("page", "Application", `/api${project.path}/assessments/${id}/screens/${screen.number}`, screen.page_height)}
        </div>
      </section>
      <Findings
        assessment={id}
        agent="visual"
        findings={r.findings}
        categoryOf={(f) => CATEGORIES[f.category] ?? f.category}
        marks={{ selected, show }}
      />
    </>
  );
}

function Picture({
  title,
  source,
  width,
  height,
  marks,
  selected,
  onSelect,
}: {
  title: string;
  source: string | null;
  width: number;
  height: number;
  marks: { finding: VisualFinding; number: number; box: PixelBox }[];
  selected: string | null;
  onSelect: (key: string) => void;
}) {
  return (
    <div className="relative overflow-hidden rounded-xl border bg-card shadow-card" style={{ aspectRatio: `${width} / ${height}` }}>
      {source ? (
        // eslint-disable-next-line @next/next/no-img-element -- served by the API, behind the session cookie
        <img src={source} alt={title} className="size-full" />
      ) : (
        <p className="p-4 text-sm text-muted-foreground">There is no picture of this screen.</p>
      )}
      {marks.map(({ finding: f, number, box: [x, y, w, h] }, n) => {
        const active = f.key === selected;
        const serious = SEVERITIES[f.severity].tone !== "neutral";
        // Several findings about one thing would hide each other's number.
        const outside = (x + w) / width < 0.85; // next to the box, so that it doesn't cover the words
        const before = marks.slice(0, n).filter((m) => m.box[0] === x && m.box[1] === y).length;
        return (
          <button
            key={`${f.key}-${n}`}
            type="button"
            onClick={() => onSelect(f.key)}
            aria-label={`${number}. ${f.title}`}
            title={`${number}. ${f.title}`}
            className={cn(
              "absolute rounded-xs border-2 transition-[background-color,border-color]",
              serious ? "border-chart-failed/80 hover:bg-chart-failed/15" : "border-input hover:bg-input/15",
              active && "z-10 border-3 border-marker-ink bg-marker/35 ring-2 ring-marker",
            )}
            style={{
              left: `${(x / width) * 100}%`,
              top: `${(y / height) * 100}%`,
              width: `${(w / width) * 100}%`,
              height: `${(h / height) * 100}%`,
            }}
          >
            <span
              aria-hidden
              className={cn(
                "absolute -top-0.5 rounded-sm px-1 text-xs leading-4 font-semibold tabular-nums",
                serious ? "bg-destructive text-white dark:text-background" : "bg-foreground text-background",
              )}
              style={outside ? { left: `calc(100% + ${before * 1.4 + 0.2}rem)` } : { right: `${before * 1.4}rem` }}
            >
              {number}
            </span>
          </button>
        );
      })}
    </div>
  );
}
