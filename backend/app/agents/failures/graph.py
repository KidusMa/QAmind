"""Failure Investigation, Bug Report and Duplicate Bug agents, one after the other on the failures of a test run.

gather_context -> investigate (once per group of failures) -> report -> compare
"""

import logging
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from sqlalchemy import select

from app import knowledge, llm
from app.agents.failures import prompts, rules, similar
from app.agents.failures.evidence import Failure, as_text
from app.agents.failures.schema import Comparisons, Draft, Drafts, Finding, Verdict
from app.agents.requirements.grounding import SourceText
from app.agents.steps import logged_step
from app.db import new_session
from app.models import Document

log = logging.getLogger(__name__)

_MIN_SCORE = 0.5
_MAX_ASKED = 20  # groups per run that the model looks at
_BATCH = 10  # defects per call that writes reports
MIN_PROBABILITY = 30  # below this, an issue isn't worth showing


@dataclass
class Known:
    """An existing bug or issue that a new report may repeat."""

    kind: str  # bug or issue
    id: str
    key: str
    title: str
    text: str
    state: str
    url: str | None


@dataclass
class Context:
    analysis_id: uuid.UUID
    project_id: uuid.UUID
    groups: list[tuple[str, list[Failure]]]
    load_screenshot: Callable[[Failure], bytes | None]
    refresh_issues: Callable[[], str | None]  # returns a note when the tracker can't be read
    find_similar: Callable[[str], list[Known]]
    use_model: bool


class State(TypedDict, total=False):
    related: list[list[dict[str, Any]]]
    findings: list[dict[str, Any]]
    drafts: list[dict[str, Any]]
    matches: list[list[dict[str, Any]]]
    notes: list[str]


@logged_step("gather_context")
def gather_context(state: State, runtime: Runtime[Context]):
    ctx, related = runtime.context, []
    for _, failures in ctx.groups[:_MAX_ASKED] if ctx.use_model else []:
        f = failures[0]
        found = knowledge.search(ctx.project_id, [f"{f.title}. {f.expected}"[:400]], limit=4)
        found = [p for p in found if p.score >= _MIN_SCORE]
        ids = {uuid.UUID(p.document_id) for p in found}
        with new_session() as db:
            titles = dict(db.execute(select(Document.id, Document.title).where(Document.id.in_(ids))).all())
        related.append(
            [
                {"title": titles[uuid.UUID(p.document_id)], **asdict(p)}
                for p in found
                if uuid.UUID(p.document_id) in titles
            ]
        )
    count = sum(len(f) for _, f in ctx.groups)
    facts = {"failures": count, "groups": len(ctx.groups), "passages": sum(map(len, related))}
    return {"related": related, "findings": [], "notes": []}, facts


@logged_step("investigate")
def investigate(state: State, runtime: Runtime[Context]):
    ctx, number = runtime.context, len(state["findings"])
    if not ctx.use_model or number >= _MAX_ASKED:
        rest = [rules.investigate(f).model_dump(mode="json") for _, f in ctx.groups[number:]]
        notes = state["notes"]
        if ctx.use_model:
            notes = [
                *notes,
                f"The AI model looked at the first {_MAX_ASKED} problems. The others were sorted by fixed rules.",
            ]
        return {"findings": state["findings"] + rest, "notes": notes}, {}
    failures = ctx.groups[number][1]
    if failures[0].message.startswith("Set ") and failures[0].outcome == "blocked":
        finding, usage = rules.investigate(failures), {}  # the message already says everything
    else:
        picture = ctx.load_screenshot(failures[0])
        pictures = [llm.Picture("The page at the end of the first test:", picture)] if picture else []
        related = state["related"][number]
        finding, usage = llm.ask(
            Finding, prompts.INVESTIGATE, prompts.investigate_input(failures, related), pictures
        )
        finding = check_evidence(finding, failures, related)
    return {"findings": [*state["findings"], finding.model_dump(mode="json")]}, usage


def check_evidence(finding: Finding, failures: list[Failure], related: list[dict]) -> Finding:
    """Leave out quotes that aren't in the record. A cause without any proof can't have a high confidence."""
    record = "\n".join([*map(as_text, failures), *(r["text"] for r in related)])
    source = SourceText(record)
    kept = [
        e for e in finding.evidence if e.quote.strip() and (e.source == "screenshot" or source.find(e.quote))
    ]
    confidence = min(max(finding.confidence, 0), 100)
    if not any(e.source != "screenshot" for e in kept):
        confidence = min(confidence, 50)
    return finding.model_copy(
        update={"evidence": kept, "confidence": confidence, "title": finding.title[:300]}
    )


def _after_investigate(state: State, runtime: Runtime[Context]) -> str:
    return "investigate" if len(state["findings"]) < len(runtime.context.groups) else "report"


@logged_step("report")
def report(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    findings = [Finding(**f) for f in state["findings"]]
    defects = [n for n, f in enumerate(findings) if f.verdict == Verdict.defect]
    drafts: list[Draft] = []
    total: dict[str, int] = {}
    for start in range(0, len(defects), _BATCH) if ctx.use_model else []:
        batch = defects[start : start + _BATCH]
        text = "\n\n".join(
            f'<failure number="{n + 1}">\nProblem: {findings[n].title}\nCause: {findings[n].root_cause}\n'
            + "\n".join(f"Test: {f.title}\n{as_text(f)[:6000]}" for f in ctx.groups[n][1][:2])
            + "\n</failure>"
            for n in batch
        )
        reply, usage = llm.ask(Drafts, prompts.REPORT, text)
        total = {k: total.get(k, 0) + v for k, v in usage.items()}
        left = {n + 1 for n in batch}
        for d in reply.bugs:
            covered = sorted(set(d.failures) & left)
            left -= set(covered)
            if covered:
                drafts.append(d.model_copy(update={"failures": covered, "title": d.title[:300]}))
    covered = {n for d in drafts for n in d.failures}
    drafts += [rules.report(n + 1, ctx.groups[n][1], findings[n]) for n in defects if n + 1 not in covered]
    return {"drafts": [d.model_dump() for d in drafts]}, {"bugs": len(drafts)} | total


@logged_step("compare")
def compare(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    drafts = [Draft(**d) for d in state["drafts"]]
    if not drafts:
        return {"matches": []}, {}
    note = ctx.refresh_issues()
    texts = []
    for d in drafts:
        cause = state["findings"][d.failures[0] - 1]["root_cause"]
        texts.append((d.title, f"{d.actual}\n{cause}\n" + "\n".join(d.steps)))
    matches, usage = find_duplicates(texts, ctx.find_similar, ctx.use_model)
    found = sum(m["probability"] >= 80 for ms in matches for m in ms[:1])
    notes = [*state["notes"], note] if note else state["notes"]
    return {"matches": matches, "notes": notes}, {"duplicates": found} | usage


def find_duplicates(
    reports: list[tuple[str, str]], find_similar: Callable[[str], list[Known]], use_model: bool
) -> tuple[list[list[dict[str, Any]]], dict[str, int]]:
    """For each report, given as title and text, the issues that may describe the same defect. Best first."""
    candidates = [find_similar(f"{title}\n{text}") for title, text in reports]
    result: list[list[dict[str, Any]]] = [[] for _ in reports]
    usage: dict[str, int] = {}

    def add(n: int, known: Known, probability: int, reason: str) -> None:
        if probability >= MIN_PROBABILITY:
            fields = {k: v for k, v in asdict(known).items() if k != "text"}
            result[n].append(fields | {"probability": min(probability, 100), "reason": reason})

    if use_model and any(candidates):
        blocks = []
        for n, ((title, text), known) in enumerate(zip(reports, candidates, strict=True), 1):
            if known:
                listed = "\n".join(
                    f'<issue number="{i}" state="{k.state}">\n{k.title}\n{k.text[:1500]}\n</issue>'
                    for i, k in enumerate(known, 1)
                )
                blocks.append(f'<report number="{n}">\n{title}\n{text[:2000]}\n{listed}\n</report>')
        reply, usage = llm.ask(Comparisons, prompts.COMPARE, "\n\n".join(blocks))
        for c in reply.comparisons:
            if 1 <= c.report <= len(reports) and 1 <= c.issue <= len(candidates[c.report - 1]):
                add(c.report - 1, candidates[c.report - 1][c.issue - 1], c.probability, c.reason)
    else:
        for n, ((title, text), known) in enumerate(zip(reports, candidates, strict=True)):
            for k in known:
                add(
                    n, k, similar.probability(title, text, k.title, k.text), "Judged by the words they share."
                )
    for n, found in enumerate(result):
        best: dict[str, dict] = {}
        for m in sorted(found, key=lambda m: -m["probability"]):
            best.setdefault(m["id"], m)
        result[n] = list(best.values())
    return result, usage


def build_graph(checkpointer):
    graph = StateGraph(State, context_schema=Context)
    for node in (gather_context, investigate, report, compare):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "gather_context")
    graph.add_edge("gather_context", "investigate")
    graph.add_conditional_edges("investigate", _after_investigate, ["investigate", "report"])
    graph.add_edge("report", "compare")
    graph.add_edge("compare", END)
    return graph.compile(checkpointer=checkpointer)
