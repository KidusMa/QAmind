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
import { useTitle } from "@/lib/hooks";
import { cn, plural, when } from "@/lib/utils";
import { useProject } from "@/components/layout/project-frame";
import { AgentLog, AgentProgress, DESIGN_STEPS } from "@/components/shared/agent-steps";
import { DesignArt } from "@/components/shared/art";
import { SplitView, useSide } from "@/components/shared/split-view";
import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { DetailSkeleton, Loading, Skeleton } from "@/components/ui/skeleton";
import { Empty, LoadError } from "@/components/ui/states";
import { DesignFindings, firstDesignSection } from "./design-findings";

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

  const [side, setSide] = useSide("result");
  useTitle(design?.title);

  if (!design) {
    return error ? <LoadError error={error} className="mx-auto my-16 w-full max-w-lg" /> : <DetailSkeleton />;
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

  /** From a finding to its screen, or without `screen`, from a mark on a screen to its finding. */
  function select(id: string, screen?: number) {
    setSelected(id);
    setSide(screen === undefined ? "result" : "source");
    const target = screen === undefined ? `finding-${id}` : `screen-${screen}`;
    requestAnimationFrame(() =>
      window.document.getElementById(target)?.scrollIntoView({ block: "nearest", behavior: "smooth" }),
    );
  }

  return (
    <SplitView
      title={design.title}
      side={side}
      onSide={setSide}
      description={
        <>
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
        </>
      }
      actions={
        <>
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
            <Button onClick={start} busy={busy || running} disabled={importing || design.status !== "ready"}>
              {!busy && !running && <ScanSearch />}
              {running ? "Reviewing…" : history?.length ? "Review again" : "Review design"}
            </Button>
          )}
          <FormError>{actionError || design.error}</FormError>
        </>
      }
      source={{
        label: "Screens",
        short: "Screens",
        content: (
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
        ),
      }}
      result={{
        label: "Review",
        short: "Review",
        content: (
          <>
            {(!history || (reviewId && !review)) && (
              <Loading className="grid gap-4">
                <Skeleton className="h-40 rounded-xl" />
                <Skeleton className="h-9 w-3/4 rounded-full" />
                <Skeleton className="h-28 rounded-xl" />
              </Loading>
            )}
            {history?.length === 0 && (
              <Empty art={<DesignArt />} title="Not reviewed yet">
                The review checks accessibility and consistency, looks for states nobody designed, and writes UI test cases.
                It ends with a score for how ready the design is to build.
              </Empty>
            )}
            {history && history.length > 1 && (
              <div className="mb-5 flex flex-wrap items-center gap-2 text-sm">
                <span aria-hidden>Review from</span>
                <Select
                  aria-label="Review from"
                  className="w-56"
                  value={reviewId ?? undefined}
                  onChange={(id) => {
                    setChosen(id);
                    setSelected(null);
                  }}
                  options={history.map((h) => ({ value: h.id, label: when(h.created_at) }))}
                />
              </div>
            )}
            {outdated && (
              <p className="mb-5 rounded-lg bg-medium-soft px-3 py-2 text-sm text-medium">
                The design was imported again after this review. The screens shown are the ones that were reviewed.
              </p>
            )}
            {review && running && <AgentProgress steps={review.steps} labels={DESIGN_STEPS} title="Reviewing" />}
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
          </>
        ),
      }}
    />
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
          <span className="text-muted-foreground">{screen.number}. </span>
        )}
        <span className="font-medium break-words">{screen.name}</span>
      </p>
      <div
        className={cn("relative overflow-hidden rounded-xl border bg-card shadow-card transition-shadow", whole && "outline-3 outline-marker")}
        style={{ aspectRatio: `${screen.width} / ${screen.height}` }}
      >
        {source ? (
          // eslint-disable-next-line @next/next/no-img-element -- served by the API, behind the session cookie
          <img src={source} alt={`Picture of ${screen.purpose || screen.name}`} loading="lazy" className="size-full" />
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
                "absolute rounded-xs border-2 border-chart-failed/70 transition-[background-color,border-color] hover:bg-chart-failed/15",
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
