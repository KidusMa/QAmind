"""Test Case Generator.

gather_context -> write (once per part of the document and group of categories) -> automate (once per group of cases) -> assemble
"""

import logging
import uuid
from dataclasses import asdict, dataclass
from itertools import groupby
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from sqlalchemy import select

from app import knowledge, llm
from app.agents.reading import Reader, Span, progress
from app.agents.steps import logged_step
from app.agents.test_cases import adapt, prompts
from app.agents.test_cases.schema import Automated, Written, WrittenCase
from app.agents.test_cases.style import Style, title_key
from app.db import new_session
from app.models import Document
from app.testing.cases import CaseDraft, Category
from app.testing.script import BrowserScript, Step

log = logging.getLogger(__name__)

_GROUPS = [
    [Category.functional, Category.negative, Category.boundary],
    [Category.security, Category.performance, Category.accessibility],
    [Category.localization, Category.compatibility, Category.responsive, Category.visual],
]
_BATCH = 15  # cases per automation call
_MIN_SCORE = 0.5
_MAX_KNOWN = 300  # titles of other cases to show the model
_MAX_QUERIES = 40


@dataclass
class Listed:
    """A requirement that an earlier analysis found."""

    id: str
    text: str
    place: int  # where it is in the document


@dataclass
class Context:
    analysis_id: uuid.UUID
    project_id: uuid.UUID
    document_id: uuid.UUID | None
    reader: Reader
    requirements: list[Listed]
    existing: list[str]
    # Cases that follow from fixed rules. None means that a model writes them.
    ready_made: list[WrittenCase] | None
    style: Style | None = None  # of the sample test cases, if there are any
    # Titles of ready-made cases that the document doesn't describe. A person confirms what they expect.
    common: frozenset[str] = frozenset()


class State(TypedDict, total=False):
    related: list[dict[str, Any]]
    todo: list[tuple[int, int, int]]  # start and end of a part of the document, and a group of categories
    done: int  # how many of those
    origins: list[Span]  # the part that each case is about
    cases: list[dict[str, Any]]
    batches_done: int
    scripts: dict[str, dict[str, Any]]
    drafts: list[dict[str, Any]]
    notes: list[str]
    samples: int


@logged_step("gather_context")
def gather_context(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    # The start of each paragraph is enough to find documents on the same subject.
    paragraphs = [p.strip()[:400] for p in ctx.reader.text.split("\n\n") if len(p.strip()) > 40]
    step = (
        1 if len(ctx.reader.spans) == 1 else len(paragraphs) // _MAX_QUERIES + 1
    )  # from all of a long document
    queries = paragraphs[::step][:_MAX_QUERIES] or [ctx.reader.title]
    found = knowledge.search(ctx.project_id, queries, limit=12, exclude_document=ctx.document_id)
    found = [p for p in found if p.score >= _MIN_SCORE]
    ids = {uuid.UUID(p.document_id) for p in found}
    with new_session() as db:
        titles = dict(db.execute(select(Document.id, Document.title).where(Document.id.in_(ids))).all())
    related = [
        {"title": titles[uuid.UUID(p.document_id)], **asdict(p)}
        for p in found
        if uuid.UUID(p.document_id) in titles
    ]
    start = {
        "related": related,
        "todo": [(*span, group) for span in ctx.reader.spans for group in range(len(_GROUPS))],
        "done": 0,
        "cases": [],
        "origins": [],
        "batches_done": 0,
        "scripts": {},
    }
    return start, {"passages": len(related)}


@logged_step("write")
def write(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    if ctx.ready_made is not None:
        cases = [c.model_dump(mode="json") for c in ctx.ready_made]
        origins = [ctx.reader.spans[0]] * len(cases)
        return {"cases": cases, "origins": origins, "done": len(state["todo"])}, {"cases": len(cases)}
    related = [
        (r["title"], knowledge.Passage(**{k: v for k, v in r.items() if k != "title"}))
        for r in state["related"]
    ]
    known = (ctx.existing + [c["title"] for c in state["cases"]])[-_MAX_KNOWN:]
    todo, done = state["todo"], state["done"]
    start, end, group = todo[done]
    # One group can need smaller parts than another, because its answers are longer.
    spans = [(s, e) for s, e, g in todo if g == group]
    number = spans.index((start, end))
    source = _source(ctx, (start, end), spans)
    try:
        reply, usage = llm.ask(
            Written,
            prompts.WRITE_LIKE_SAMPLES if ctx.style else prompts.WRITE,
            prompts.write_input(
                source, related, known, _GROUPS[group], ctx.style.samples if ctx.style else []
            ),
        )
    except llm.TooLong:
        smaller = ctx.reader.cut(spans, number)
        if smaller is None:
            raise
        halves = [(*span, group) for span in smaller if span not in spans]
        todo = [*todo[:done], *halves, *todo[done + 1 :]]
        return {"todo": todo}, {"cut": 1, "next_part": number + 1, "parts": len(smaller)}
    new = [c.model_dump(mode="json") for c in reply.cases]
    following = None
    if done + 1 < len(todo):  # the same part for the next group of categories, or the next part
        following = number + ((todo[done + 1][0], todo[done + 1][1]) != (start, end))
    counts = progress(number, len(spans), following)
    update = {
        "cases": state["cases"] + new,
        "origins": state["origins"] + [(start, end)] * len(new),
        "done": done + 1,
    }
    return update, counts | {"cases": len(new)} | usage


def _source(ctx: Context, span: Span, spans: list[Span] | None = None) -> str:
    """One part of the document, with the requirements that are in it."""
    start, end = span
    text = ctx.reader.text_of(span)
    if lines := [f"{r.id}: {r.text}" for r in ctx.requirements if start <= r.place < end]:
        text += "\n\n<requirements>\n" + "\n".join(lines) + "\n</requirements>"
    return prompts.source(ctx.reader.title, text, ctx.reader.context(span, spans))


def _after_write(state: State, runtime: Runtime[Context]) -> str:
    if state["done"] < len(state["todo"]):
        return "write"
    return "automate" if _batches(state) else "assemble"


def _batches(state: State) -> list[tuple[Span, list[tuple[int, WrittenCase]]]]:
    """Cases that a browser can check, a few at a time, with the part of the document that they are about."""
    cases = zip(state["cases"], state["origins"], strict=True)
    found = [(tuple(origin), n, WrittenCase(**c)) for n, (c, origin) in enumerate(cases, 1) if c["browser"]]
    batches = []
    for origin, group in groupby(found, key=lambda x: x[0]):
        numbered = [(n, c) for _, n, c in group]
        batches += [(origin, numbered[i : i + _BATCH]) for i in range(0, len(numbered), _BATCH)]
    return batches


@logged_step("automate")
def automate(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    batches, number = _batches(state), state["batches_done"]
    origin, batch = batches[number]
    try:
        reply, usage = llm.ask(
            Automated, prompts.AUTOMATE, prompts.automate_input(_source(ctx, origin), batch)
        )
    except llm.TooLong:
        if len(ctx.reader.spans) == 1:
            raise
        log.warning("the browser steps of %d cases were too long, so they stay manual", len(batch))
        return {"batches_done": number + 1}, {"automated": 0}
    wanted = {n for n, _ in batch}
    scripts = dict(state["scripts"])
    for a in reply.automations:
        try:
            lines = [Step(s.action, s.name, s.kind, s.value).line() for s in a.steps]
            script = BrowserScript(lines=lines)
        except ValueError:
            continue  # no steps, or steps that would check nothing: the case stays manual
        if a.case in wanted:
            scripts[str(a.case)] = {"script": script.model_dump(), "changes_data": a.changes_data}
    counts = {"automated": len(scripts) - len(state["scripts"])}
    return {"scripts": scripts, "batches_done": number + 1}, counts | usage


def _after_automate(state: State, runtime: Runtime[Context]) -> str:
    return "automate" if state["batches_done"] < len(_batches(state)) else "assemble"


@logged_step("assemble")
def assemble(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    ids = [r.id for r in ctx.requirements]
    known = set(ids)
    drafts, notes = [], []
    written = [WrittenCase(**c) for c in state["cases"]]
    if ctx.style:
        written = [ctx.style.tidy(c) for c in written]
        # Repeats must not use up numbers, so they lose theirs and are left out when the cases are saved.
        taken = {title_key(t) for t in ctx.existing}
        fresh = []
        for n, c in enumerate(written):
            if (key := title_key(c.title)) not in taken:
                taken.add(key)
                fresh.append(n)
        renamed = ctx.style.number([written[n] for n in fresh], ctx.existing, ctx.reader.title)
        for n, c in zip(fresh, renamed, strict=True):
            written[n] = c
        notes += ctx.style.differences(renamed)
        if ctx.ready_made is not None and (open_ := adapt.open_steps(renamed)):
            notes.append(
                f"{open_} have a step in [brackets] to complete, because the document doesn't say how it is done."
            )
    before = {title_key(t) for t in ctx.existing}
    usual = {title_key(c.title) for c in written} & ctx.common - before
    if usual:
        notes.append(
            f"{len(usual)} are common checks that the document doesn’t describe, such as wrong input, a lost connection or "
            "a phone. Confirm what they expect, and delete those that don’t fit."
        )
    for number, case in enumerate(written, 1):
        drafts.append(
            CaseDraft(
                **case.model_dump(exclude={"requirement_ids", "browser"}),
                refs=[r for r in case.requirement_ids if r in known],
                **state["scripts"].get(str(number), {}),
            )
        )
    covered = {r for d in drafts for r in d.refs}
    if known and (missed := [r for r in ids if r not in covered]):
        notes.append(f"No test case refers to {', '.join(missed)}.")
    return {
        "drafts": [d.model_dump(mode="json") for d in drafts],
        "notes": notes,
        "samples": len(ctx.style.samples) if ctx.style else 0,
    }, {"cases": len(drafts)}


def build_graph(checkpointer):
    graph = StateGraph(State, context_schema=Context)
    for node in (gather_context, write, automate, assemble):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "gather_context")
    graph.add_edge("gather_context", "write")
    graph.add_conditional_edges("write", _after_write, ["write", "automate", "assemble"])
    graph.add_conditional_edges("automate", _after_automate, ["automate", "assemble"])
    graph.add_edge("assemble", END)
    return graph.compile(checkpointer=checkpointer)
