"use client";

import { Download, FileDown, ScanSearch } from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import {
  api,
  isActive,
  KINDS,
  messageOf,
  useApi,
  type Analysis,
  type AnalysisSummary,
  type Chunk,
  type DocText,
  type Section,
} from "@/lib/api";
import { useTitle } from "@/lib/hooks";
import { when } from "@/lib/utils";
import { useProject } from "@/components/layout/project-frame";
import { AgentLog, AgentProgress, REQUIREMENT_STEPS } from "@/components/shared/agent-steps";
import { DocumentArt } from "@/components/shared/art";
import { SplitView, useSide } from "@/components/shared/split-view";
import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { DetailSkeleton, Loading, Skeleton } from "@/components/ui/skeleton";
import { Empty, LoadError } from "@/components/ui/states";
import { DocumentParts } from "./document-parts";
import { Findings, firstSection } from "./findings";
import { SourceText, type Mark } from "./source-text";

const LINKED = "linked";

export function DocumentReview({
  documentId,
  linked: linkedFrom,
}: {
  documentId: string;
  linked: { start: number; end: number } | null;
}) {
  const project = useProject();
  const path = `${project.path}/documents/${documentId}`;
  const { data: document, error } = useApi<DocText>(path);
  const { data: chunks } = useApi<Chunk[]>(document?.status === "ready" ? `${path}/chunks` : null);
  const { data: history, mutate: reloadHistory } = useApi<AnalysisSummary[]>(
    `${project.path}/analyses?document_id=${documentId}`,
  );
  const [chosen, setChosen] = useState<string | null>(null);
  const analysisId = chosen ?? history?.[0]?.id ?? null;
  const { data: analysis } = useApi<Analysis>(analysisId && `${project.path}/analyses/${analysisId}`, {
    refreshInterval: (latest) => (!latest || isActive(latest.status) ? 1000 : 0),
  });

  const [pickedSection, setSection] = useState<Section | null>(null);
  /** The passage that a link or the list of parts points at. */
  const [linked, setLinked] = useState(linkedFrom);
  const [selected, setSelected] = useState<string | null>(linked ? LINKED : null);
  const [startError, setStartError] = useState("");
  const [starting, setStarting] = useState(false);

  const items = analysis?.result?.items;
  const section = pickedSection ?? (items ? firstSection(items) : null);
  const marks = useMemo<Mark[]>(() => {
    const found = (items ?? []).flatMap((i) =>
      i.section === section && i.start !== null && i.end !== null ? [{ id: i.id, start: i.start, end: i.end }] : [],
    );
    return linked && selected === LINKED ? [{ id: LINKED, ...linked }, ...found] : found;
  }, [items, section, linked, selected]);
  const [side, setSide] = useSide(linked ? "source" : "result");
  /** From a mark in the text to its finding. */
  const showFinding = useCallback(
    (id: string) => {
      setSelected(id);
      setSide("result");
      requestAnimationFrame(() =>
        window.document.getElementById(`finding-${id}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" }),
      );
    },
    [setSide],
  );
  /** To the first line of a part. */
  function showPart({ start }: Chunk) {
    const line = document?.text?.indexOf("\n", start) ?? -1;
    setLinked({ start, end: line === -1 ? start + 80 : Math.min(line, start + 200) });
    setSelected(LINKED);
  }
  useTitle(document?.title);

  if (!document) {
    return error ? <LoadError error={error} className="mx-auto my-16 w-full max-w-lg" /> : <DetailSkeleton />;
  }

  async function start() {
    setStarting(true);
    setStartError("");
    try {
      const created = await api<Analysis>(`${path}/analyses`, "POST");
      await reloadHistory();
      setChosen(created.id);
      setSection(null);
      setSelected(null);
    } catch (e) {
      setStartError(messageOf(e));
    }
    setStarting(false);
  }

  const running = isActive(analysis?.status);
  return (
    <SplitView
      title={document.title}
      description={`${KINDS[document.kind]}, added ${when(document.created_at)}`}
      side={side}
      onSide={setSide}
      actions={
        <>
          <Button variant="outline" asChild>
            <a href={`/api${path}/file`}>
              <Download /> Original
            </a>
          </Button>
          {analysis?.status === "ready" && (
            <Button variant="outline" asChild>
              <a href={`/api${project.path}/analyses/${analysis.id}/export.md`}>
                <FileDown /> Export findings
              </a>
            </Button>
          )}
          {project.canEdit && document.status === "ready" && (
            <Button onClick={start} busy={starting || running}>
              {!starting && !running && <ScanSearch />}
              {running ? "Analyzing…" : history?.length ? "Analyze again" : "Analyze requirements"}
            </Button>
          )}
          <FormError>{startError}</FormError>
        </>
      }
      source={{
        label: "Document text",
        short: "Document",
        className: "bg-card",
        content: document.text ? (
          <>
            {!!chunks?.length && <DocumentParts chunks={chunks} path={path} onShow={showPart} />}
            <SourceText text={document.text} marks={marks} selected={selected} side={side} onSelect={showFinding} />
          </>
        ) : (
          <p className="text-muted-foreground">{document.error ?? "This document is still being processed."}</p>
        ),
      }}
      result={{
        label: "Analysis",
        short: "Findings",
        content: (
          <>
            {(!history || (analysisId && !analysis)) && (
              <Loading className="grid gap-4">
                <Skeleton className="h-16 rounded-lg" />
                <Skeleton className="h-9 w-3/4 rounded-full" />
                <Skeleton className="h-28 rounded-xl" />
                <Skeleton className="h-28 rounded-xl" />
              </Loading>
            )}
            {history?.length === 0 && (
              <Empty art={<DocumentArt />} title="Not analyzed yet">
                The analysis lists requirements and business rules, then points out what is ambiguous, missing or risky, with
                a link to the wording each finding is about.
              </Empty>
            )}
            {history && history.length > 1 && (
              <div className="mb-5 flex flex-wrap items-center gap-2 text-sm">
                <span aria-hidden>Analysis from</span>
                <Select
                  aria-label="Analysis from"
                  className="w-56"
                  value={analysisId ?? undefined}
                  onChange={(id) => {
                    setChosen(id);
                    setSelected(null);
                  }}
                  options={history.map((h) => ({ value: h.id, label: when(h.created_at) }))}
                />
              </div>
            )}
            {analysis && running && <AgentProgress steps={analysis.steps} labels={REQUIREMENT_STEPS} />}
            {analysis?.status === "failed" && (
              <div role="alert">
                <h2 className="text-lg font-semibold">The analysis did not finish</h2>
                <p className="mt-1 text-destructive">{analysis.error}</p>
              </div>
            )}
            {analysis?.result && section && (
              <Findings
                report={analysis.result}
                engine={analysis.engine}
                section={section}
                onSection={(s) => {
                  setSection(s);
                  setSelected(null);
                }}
                selected={selected}
                onSelect={(id) => {
                  setSelected(id);
                  setSide("source");
                }}
                projectPath={project.path}
              />
            )}
            {analysis && !running && (
              <AgentLog steps={analysis.steps} engine={analysis.engine} labels={REQUIREMENT_STEPS} />
            )}
          </>
        ),
      }}
    />
  );
}
