"""Requirement Analysis Agent.

extract (once per part) -> gather_context -> review (once per part) -> assemble

State is checkpointed after each node, so a retry continues from the last finished step instead of paying
for it again.
"""

import math
import uuid
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from sqlalchemy import select

from app import knowledge, llm
from app.agents.reading import Reader, Span, progress
from app.agents.requirements.engines import Engine
from app.agents.requirements.grounding import SourceText
from app.agents.requirements.schema import Extraction, Item, Report, Review, Section, Source
from app.agents.steps import logged_step
from app.db import new_session
from app.models import Document

_MIN_SCORE = 0.5
_MAX_RELATED = 12
_MAX_QUERIES = 50
_MAX_LISTED = 6_000  # characters of titles from other parts


@dataclass
class Context:
    analysis_id: uuid.UUID
    project_id: uuid.UUID
    document_id: uuid.UUID
    reader: Reader
    engine: Engine


class State(TypedDict, total=False):
    spans: list[Span]  # the parts of the document, see app/agents/reading.py
    parts_read: int
    extraction: dict[str, Any]
    places: list[int]  # where each requirement is in the document
    summaries: list[str]
    related: list[dict[str, Any]]
    parts_reviewed: int
    review: dict[str, Any]
    report: dict[str, Any]


def _same(text: str) -> str:
    return " ".join(text.split()).casefold().rstrip(".")


def _progress(spans: list[Span], number: int) -> dict[str, int]:
    return progress(number, len(spans), number + 1 if number + 1 < len(spans) else None)


@logged_step("extract")
def extract(state: State, runtime: Runtime[Context]):
    ctx, reader = runtime.context, runtime.context.reader
    spans, number = state.get("spans") or reader.spans, state.get("parts_read", 0)
    text = reader.text_of(spans[number])
    try:
        found, usage = ctx.engine.extract(reader.title, text, reader.context(spans[number], spans))
    except llm.TooLong:
        smaller = reader.cut(spans, number)
        if smaller is None:
            raise
        return {"spans": smaller, "parts_read": number}, {
            "cut": 1,
            "next_part": number + 1,
            "parts": len(smaller),
        }

    merged = (
        Extraction(**state["extraction"])
        if number
        else Extraction.model_construct(summary="", actors=[], business_rules=[], requirements=[])
    )
    places, summaries = list(state.get("places", [])), [*state.get("summaries", []), found.summary]
    known = {_same(a.name) for a in merged.actors}
    merged.actors += [a for a in found.actors if _same(a.name) not in known]
    known = {_same(r.statement) for r in merged.business_rules}
    merged.business_rules += [r for r in found.business_rules if _same(r.statement) not in known]
    known = {_same(r.statement) for r in merged.requirements}
    new = [r for r in found.requirements if _same(r.statement) not in known]
    merged.requirements += new
    source = SourceText(text) if ctx.engine.reads_parts else None
    for r in new:
        at = source.find(r.quote) if source else None
        places.append(spans[number][0] + (at[0] if at else 0))
    counts = _progress(spans, number) | {"requirements": len(new), "rules": len(found.business_rules)}

    merged.summary = found.summary
    if len(spans) > 1 and number + 1 == len(spans):
        merged.summary, extra = ctx.engine.summarize(reader.title, summaries)
        usage = {k: usage.get(k, 0) + extra.get(k, 0) for k in usage | extra}
    update = {
        "spans": spans,
        "parts_read": number + 1,
        "extraction": merged.model_dump(),
        "places": places,
        "summaries": summaries,
    }
    return update, counts | usage


def _after_extract(state: State) -> str:
    return "extract" if state["parts_read"] < len(state["spans"]) else "gather_context"


@logged_step("gather_context")
def gather_context(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    statements = [r["statement"] for r in state["extraction"]["requirements"]]
    queries = statements[:: max(1, math.ceil(len(statements) / _MAX_QUERIES))]  # from all of a long document
    found = knowledge.search(ctx.project_id, queries, limit=_MAX_RELATED, exclude_document=ctx.document_id)
    found = [p for p in found if p.score >= _MIN_SCORE]
    with new_session() as db:
        titles = dict(
            db.execute(
                select(Document.id, Document.title).where(
                    Document.id.in_({uuid.UUID(p.document_id) for p in found})
                )
            ).all()
        )
    related = [
        {"title": titles[uuid.UUID(p.document_id)], **asdict(p)}
        for p in found
        if uuid.UUID(p.document_id) in titles
    ]
    return {"related": related}, {"passages": len(related)}


@logged_step("review")
def review(state: State, runtime: Runtime[Context]):
    ctx, reader = runtime.context, runtime.context.reader
    spans, number = state["spans"], state.get("parts_reviewed", 0)
    related = [
        (r["title"], knowledge.Passage(**{k: v for k, v in r.items() if k != "title"}))
        for r in state["related"]
    ]
    extraction = Extraction(**state["extraction"])
    merged = (
        {k: list(v) for k, v in state["review"].items()} if number else {k: [] for k in Review.model_fields}
    )
    text = reader.text_of(spans[number])
    rest = {}
    if len(spans) > 1:
        extraction, rest = _for_part(extraction, state["places"], spans[number], text)
        rest["part"] = reader.context(spans[number], spans)
        rest["reported"] = _listed(x["title"] for k in ("missing_requirements", "risks") for x in merged[k])
    try:
        found, usage = ctx.engine.review(reader.title, text, extraction, related, **rest)
    except llm.TooLong:
        smaller = reader.cut(spans, number)
        if smaller is None:
            raise
        return {"spans": smaller}, {"cut": 1, "next_part": number + 1, "parts": len(smaller)}
    known = {(k, _same(x["title"])) for k in ("missing_requirements", "risks") for x in merged[k]}
    for k, entries in found.model_dump().items():
        merged[k] += [x for x in entries if (k, _same(x.get("title", ""))) not in known]
    return {"review": merged, "parts_reviewed": number + 1}, _progress(spans, number) | usage


def _after_review(state: State) -> str:
    return "review" if state.get("parts_reviewed", 0) < len(state["spans"]) else "assemble"


def _for_part(
    extraction: Extraction, places: list[int], span: Span, text: str
) -> tuple[Extraction, dict[str, Any]]:
    """What was extracted from one part, with the numbers it has in the whole document, and what the others hold."""
    numbered = list(enumerate(zip(extraction.requirements, places, strict=True), 1))
    here = {n: r for n, (r, place) in numbered if span[0] <= place < span[1]}
    source = SourceText(text)
    part = Extraction(
        summary=extraction.summary,
        actors=extraction.actors,
        business_rules=[b for b in extraction.business_rules if source.find(b.quote)],
        requirements=list(here.values()),
    )
    others = _listed(f"REQ-{n}: {r.title}" for n, (r, _) in numbered if n not in here)
    return part, {"numbers": list(here), "elsewhere": others}


def _listed(titles: Iterable[str]) -> str:
    """As many as a small model has room for, taken evenly from the whole document."""
    lines = [f"- {t[:100]}" for t in titles]
    return "\n".join(lines[:: max(1, math.ceil(sum(map(len, lines)) / _MAX_LISTED))])


@logged_step("assemble")
def assemble(state: State, runtime: Runtime[Context]):
    report = build_report(
        runtime.context.reader.text, Extraction(**state["extraction"]), Review(**state["review"])
    )
    report.sources = [
        Source(document_id=r["document_id"], title=r["title"], start=r["start"], end=r["end"])
        for r in state["related"]
    ]
    quoted = [i for i in report.items if i.quote]
    located = sum(i.start is not None for i in quoted)
    return {"report": report.model_dump(mode="json")}, {"quotes": len(quoted), "quotes_found": located}


def build_report(text: str, extraction: Extraction, review: Review) -> Report:
    source = SourceText(text)
    known = {f"REQ-{n}" for n in range(1, len(extraction.requirements) + 1)}
    items: list[Item] = []

    def add(
        section: Section,
        prefix: str,
        n: int,
        *,
        refs: list[str] | None = None,
        quote: str = "",
        **fields: Any,
    ):
        span = source.find(quote)
        items.append(
            Item(
                id=f"{prefix}-{n}",
                section=section,
                quote=quote,
                refs=[r for r in refs or [] if r in known],
                start=span[0] if span else None,
                end=span[1] if span else None,
                **fields,
            )
        )

    for n, r in enumerate(extraction.requirements, 1):
        add(
            Section.requirements,
            "REQ",
            n,
            title=r.title,
            detail=r.statement,
            points=r.acceptance_criteria,
            quote=r.quote,
        )
    for n, b in enumerate(extraction.business_rules, 1):
        add(Section.rules, "RULE", n, title=b.statement, quote=b.quote)
    for n, a in enumerate(extraction.actors, 1):
        add(Section.actors, "ACTOR", n, title=a.name, detail=a.role, quote=a.quote)
    for n, m in enumerate(review.ambiguities, 1):
        add(
            Section.ambiguities,
            "AMB",
            n,
            title=m.title,
            detail=m.problem,
            question=m.question,
            severity=m.severity,
            refs=m.requirement_ids,
            quote=m.quote,
        )
    for n, g in enumerate(review.missing_requirements, 1):
        add(
            Section.missing,
            "GAP",
            n,
            title=g.title,
            detail=g.detail,
            severity=g.severity,
            refs=g.requirement_ids,
        )
    for n, c in enumerate(review.missing_criteria, 1):
        if c.requirement_id not in known:
            continue
        requirement = extraction.requirements[int(c.requirement_id.removeprefix("REQ-")) - 1]
        add(
            Section.criteria,
            "AC",
            n,
            title=requirement.title,
            detail=c.detail,
            points=c.suggested_criteria,
            refs=[c.requirement_id],
            quote=requirement.quote,
        )
    for n, k in enumerate(review.risks, 1):
        add(
            Section.risks,
            "RISK",
            n,
            title=k.title,
            detail=k.detail,
            severity=k.severity,
            refs=k.requirement_ids,
            quote=k.quote,
        )
    for n, i in enumerate(review.improvements, 1):
        add(
            Section.improvements,
            "IMP",
            n,
            title=i.title,
            detail=i.reason,
            suggestion=i.suggested_text,
            quote=i.quote,
        )
    for n, t in enumerate(review.checklist, 1):
        add(Section.checklist, "TASK", n, title=t.task, refs=t.requirement_ids)
    return Report(summary=extraction.summary, items=items)


def build_graph(checkpointer):
    graph = StateGraph(State, context_schema=Context)
    for node in (extract, gather_context, review, assemble):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "extract")
    graph.add_conditional_edges("extract", _after_extract, ["extract", "gather_context"])
    graph.add_edge("gather_context", "review")
    graph.add_conditional_edges("review", _after_review, ["review", "assemble"])
    graph.add_edge("assemble", END)
    return graph.compile(checkpointer=checkpointer)
