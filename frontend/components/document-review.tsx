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
  type DocText,
  type Section,
} from "@/lib/api";
import { when } from "@/lib/utils";
import { AgentLog, AgentProgress, REQUIREMENT_STEPS } from "./agent-steps";
import { Findings, firstSection } from "./findings";
import { useProject } from "./project-frame";
import { SourceText, type Mark } from "./source-text";
import { Button } from "./ui/button";
import { FormError, Select } from "./ui/field";

const LINKED = "linked";

export function DocumentReview({
  documentId,
  linked,
}: {
  documentId: string;
  linked: { start: number; end: number } | null;
}) {
  const project = useProject();
  const path = `${project.path}/documents/${documentId}`;
  const { data: document, error } = useApi<DocText>(path);
  const { data: history, mutate: reloadHistory } = useApi<AnalysisSummary[]>(
    `${project.path}/analyses?document_id=${documentId}`,
  );
  const [chosen, setChosen] = useState<string | null>(null);
  const analysisId = chosen ?? history?.[0]?.id ?? null;
  const { data: analysis } = useApi<Analysis>(analysisId && `${project.path}/analyses/${analysisId}`, {
    refreshInterval: (latest) => (!latest || isActive(latest.status) ? 1000 : 0),
  });

  const [pickedSection, setSection] = useState<Section | null>(null);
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
  const select = useCallback((id: string) => {
    setSelected(id);
    window.document.getElementById(`finding-${id}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, []);

  if (!document) {
    return (
      <p className="p-8 text-muted-foreground" role="status">
        {error ? error.message : "Loading…"}
      </p>
    );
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
    <main className="flex flex-1 flex-col lg:h-[calc(100dvh-6.6rem)] lg:flex-none">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-4 sm:px-6">
        <div className="min-w-0">
          <h1 className="text-xl font-semibold tracking-tight break-words">{document.title}</h1>
          <p className="text-sm text-muted-foreground">
            {KINDS[document.kind]}, added {when(document.created_at)}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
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
            <Button onClick={start} disabled={starting || running}>
              <ScanSearch /> {running ? "Analyzing…" : history?.length ? "Analyze again" : "Analyze requirements"}
            </Button>
          )}
        </div>
        <FormError>{startError}</FormError>
      </div>

      <div className="flex min-h-0 flex-1 flex-col-reverse lg:grid lg:grid-cols-2">
        <section aria-label="Document text" className="overflow-y-auto border-t bg-card px-4 py-6 sm:px-8 lg:border-t-0 lg:border-r">
          {document.text ? (
            <SourceText text={document.text} marks={marks} selected={selected} onSelect={select} />
          ) : (
            <p className="text-muted-foreground">{document.error ?? "This document is still being processed."}</p>
          )}
        </section>
        <section aria-label="Analysis" className="overflow-y-auto px-4 py-6 sm:px-6">
          {history?.length === 0 && (
            <div className="max-w-prose">
              <h2 className="text-lg font-semibold">Not analyzed yet</h2>
              <p className="mt-1 text-muted-foreground">
                The analysis lists requirements and business rules, then points out what is ambiguous, missing or risky,
                with a link to the wording each finding is about.
              </p>
            </div>
          )}
          {history && history.length > 1 && (
            <label className="mb-5 flex flex-wrap items-center gap-2 text-sm">
              Analysis from
              <Select
                className="w-auto"
                value={analysisId ?? ""}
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
              onSelect={select}
              projectPath={project.path}
            />
          )}
          {analysis && !running && (
            <AgentLog steps={analysis.steps} engine={analysis.engine} labels={REQUIREMENT_STEPS} />
          )}
        </section>
      </div>
    </main>
  );
}
