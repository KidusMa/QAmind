"use client";

import { FileDown, RefreshCw, ScanSearch } from "lucide-react";
import { useState } from "react";
import {
  api,
  isActive,
  messageOf,
  useApi,
  type Design,
  type DesignItem,
  type DesignSection,
  type Review,
  type ReviewSummary,
  type Screen,
} from "@/lib/api";
import { cn, plural, when } from "@/lib/utils";
import { AgentLog, AgentProgress, DESIGN_STEPS } from "./agent-steps";
import { DesignFindings, firstDesignSection } from "./design-findings";
import { useProject } from "./project-frame";
import { Button } from "./ui/button";
import { FormError, Select } from "./ui/field";

export function DesignReview({ designId }: { designId: string }) {
  const project = useProject();
  const path = `${project.path}/designs/${designId}`;
  const { data: design, error, mutate: reloadDesign } = useApi<Design>(path, {
    refreshInterval: (latest) => (isActive(latest?.status) ? 1500 : 0),
  });
  const { data: history, mutate: reloadHistory } = useApi<ReviewSummary[]>(`${path}/reviews`);
  const [chosen, setChosen] = useState<string | null>(null);
  const reviewId = chosen ?? history?.[0]?.id ?? null;
  const { data: review } = useApi<Review>(reviewId && `${project.path}/reviews/${reviewId}`, {
    refreshInterval: (latest) => (!latest || isActive(latest.status) ? 1000 : 0),
  });
  // A finished review keeps the screens it was made with. Until then, show the latest import.
  const { data: current } = useApi<Screen[]>(design?.imports ? `${path}/screens?import=${design.imports}` : null);
  const [pickedSection, setSection] = useState<DesignSection | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [actionError, setActionError] = useState("");
  const [busy, setBusy] = useState(false);

  if (!design) {
    return (
      <p className="p-8 text-muted-foreground" role="status">
        {error ? error.message : "Loading…"}
      </p>
    );
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setActionError("");
    try {
      await action();
    } catch (e) {
      setActionError(messageOf(e));
    }
    setBusy(false);
  }
  const start = () =>
    run(async () => {
      const created = await api<Review>(`${path}/reviews`, "POST");
      await reloadHistory();
      setChosen(created.id);
      setSection(null);
      setSelected(null);
    });
  const refresh = () =>
    run(async () => {
      await api(`${path}/refresh`, "POST");
      await reloadDesign();
    });

  const running = isActive(review?.status);
  const importing = isActive(design.status);
  const report = review?.result;
  const screens = report?.screens ?? current ?? [];
  const section = pickedSection ?? (report ? firstDesignSection(report.items) : null);
  const items = report?.items.filter((i) => i.section === section) ?? [];
  const outdated = report && design.imported_at && review.created_at < design.imported_at;

  function select(id: string, screen?: number) {
    setSelected(id);
    const target = screen === undefined ? `finding-${id}` : `screen-${screen}`;
    window.document.getElementById(target)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  return (
    <main className="flex flex-1 flex-col lg:h-[calc(100dvh-6.6rem)] lg:flex-none">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-4 sm:px-6">
        <div className="min-w-0">
          <h1 className="text-xl font-semibold tracking-tight break-words">{design.title}</h1>
          <p className="text-sm text-muted-foreground">
            {importing ? (
              <span role="status">Importing from Figma…</span>
            ) : (
              <>
                {plural(design.screen_count, "screen")}
                {design.imported_at && `, imported ${when(design.imported_at)}`}
              </>
            )}
            {design.figma_url && (
              <>
                {", "}
                <a href={design.figma_url} target="_blank" rel="noreferrer" className="text-primary underline underline-offset-4">
                  open in Figma
                </a>
              </>
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {project.canEdit && design.source === "figma" && (
            <Button variant="outline" onClick={refresh} disabled={busy || importing || running}>
              <RefreshCw /> Import again
            </Button>
          )}
          {review?.status === "ready" && (
            <Button variant="outline" asChild>
              <a href={`/api${project.path}/reviews/${review.id}/export.md`}>
                <FileDown /> Export review
              </a>
            </Button>
          )}
          {project.canEdit && (
            <Button onClick={start} disabled={busy || running || importing || design.status !== "ready"}>
              <ScanSearch /> {running ? "Reviewing…" : history?.length ? "Review again" : "Review design"}
            </Button>
          )}
        </div>
        <FormError>{actionError || design.error}</FormError>
      </div>

      <div className="flex min-h-0 flex-1 flex-col-reverse lg:grid lg:grid-cols-2">
        <section aria-label="Screens" className="overflow-y-auto border-t px-4 py-6 sm:px-6 lg:border-t-0 lg:border-r">
          <ol className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,15rem),1fr))] gap-6">
            {screens.map((s) => (
              <ScreenView
                key={s.number}
                screen={s}
                source={s.image && `/api${path}/images/${s.image}`}
                items={items}
                selected={selected}
                onSelect={(id) => select(id)}
              />
            ))}
          </ol>
        </section>
        <section aria-label="Review" className="overflow-y-auto px-4 py-6 sm:px-6">
          {history?.length === 0 && (
            <div className="max-w-prose">
              <h2 className="text-lg font-semibold">Not reviewed yet</h2>
              <p className="mt-1 text-muted-foreground">
                The review checks accessibility and consistency, looks for states nobody designed, and writes UI test cases.
                It ends with a score for how ready the design is to build.
              </p>
            </div>
          )}
          {history && history.length > 1 && (
            <label className="mb-5 flex flex-wrap items-center gap-2 text-sm">
              Review from
              <Select
                className="w-auto"
                value={reviewId ?? ""}
                onChange={(e) => {
                  setChosen(e.target.value);
                  setSelected(null);
                }}
              >
                {history.map((h) => (
                  <option key={h.id} value={h.id}>
                    {when(h.created_at)}
                  </option>
                ))}
              </Select>
            </label>
          )}
          {outdated && (
            <p className="mb-5 text-sm text-medium">
              The design was imported again after this review. The screens shown are the ones that were reviewed.
            </p>
          )}
          {review && running && <AgentProgress steps={review.steps} labels={DESIGN_STEPS} />}
          {review?.status === "failed" && (
            <div role="alert">
              <h2 className="text-lg font-semibold">The review did not finish</h2>
              <p className="mt-1 text-destructive">{review.error}</p>
            </div>
          )}
          {report && section && (
            <DesignFindings
              report={report}
              engine={review.engine}
              section={section}
              onSection={(s) => {
                setSection(s);
                setSelected(null);
              }}
              selected={selected}
              onSelect={select}
              projectPath={project.path}
            />
          )}
          {review && !running && <AgentLog steps={review.steps} engine={review.engine} labels={DESIGN_STEPS} />}
        </section>
      </div>
    </main>
  );
}

function ScreenView({
  screen,
  source,
  items,
  selected,
  onSelect,
}: {
  screen: Screen;
  source: string | null;
  items: DesignItem[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const marks = items.flatMap((item) =>
    item.places.flatMap((p, n) => (p.screen === screen.number && p.box ? [{ item, box: p.box, place: p, n }] : [])),
  );
  const whole = items.some((i) => i.id === selected && i.places.some((p) => p.screen === screen.number && !p.box));
  return (
    <li id={`screen-${screen.number}`} className={cn("scroll-my-4", screen.width > 700 && "col-span-full")}>
      <p className="mb-2 text-sm">
        {!screen.name.startsWith(String(screen.number)) && (
          <span className="text-muted-foreground tabular-nums">{screen.number}. </span>
        )}
        <span className="font-medium break-words">{screen.name}</span>
      </p>
      <div
        className={cn("relative overflow-hidden rounded-md border bg-card", whole && "outline-3 outline-marker")}
        style={{ aspectRatio: `${screen.width} / ${screen.height}` }}
      >
        {source ? (
          // eslint-disable-next-line @next/next/no-img-element -- served by the API, behind the session cookie
          <img src={source} alt={screen.purpose || screen.name} loading="lazy" className="size-full" />
        ) : (
          <p className="p-4 text-sm text-muted-foreground">There is no picture of this screen.</p>
        )}
        {marks.map(({ item, box, place, n }) => {
          const active = item.id === selected;
          return (
            <button
              key={`${item.id}-${n}`}
              onClick={() => onSelect(item.id)}
              aria-label={`${item.id}: ${item.title}${place.label ? `, ${place.label}` : ""}`}
              title={`${item.id}: ${item.title}`}
              data-selected={active || undefined}
              className={cn(
                "absolute rounded-xs border-2 border-high/70",
                place.approximate && "border-dashed",
                active && "z-10 border-3 border-marker-ink bg-marker/35 ring-2 ring-marker",
              )}
              style={{
                left: `${box[0] * 100}%`,
                top: `${box[1] * 100}%`,
                width: `${box[2] * 100}%`,
                height: `${box[3] * 100}%`,
              }}
            />
          );
        })}
      </div>
    </li>
  );
}
