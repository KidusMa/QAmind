"""Figma Design QA Agent.

measure -> gather_context -> look (once per group of screens) -> conclude -> assemble

As in the requirements agent, state is saved after each node, so a retry doesn't pay for a finished step again.
"""

import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from sqlalchemy import select

from app import knowledge
from app.agents.design import measure as checks
from app.agents.design.engines import Engine, RulesEngine
from app.agents.design.schema import (
    Conclusion,
    DesignReport,
    Item,
    Look,
    Observation,
    Place,
    ReportScreen,
    ScreenNote,
    ScreenState,
    Section,
    Source,
    Spot,
    StateCoverage,
)
from app.agents.design.score import score
from app.agents.design.snapshot import Screen, Snapshot
from app.agents.design.tokens import Tokens
from app.agents.steps import logged_step
from app.db import new_session
from app.models import Document

_GROUP = 8  # screens per model call
_MIN_SCORE = 0.5
_MAX_RELATED = 12
_PREFIX = {
    Section.accessibility: "A11Y",
    Section.consistency: "UI",
    Section.layout: "LAY",
    Section.missing: "GAP",
    Section.tests: "TEST",
    Section.checklist: "TASK",
}
_RANK = {"high": 0, "medium": 1, "low": 2, None: 3}


@dataclass
class Context:
    analysis_id: uuid.UUID
    project_id: uuid.UUID
    title: str
    snapshot: Snapshot
    tokens: Tokens | None
    load_image: Callable[[str], bytes]
    engine: Engine

    @property
    def screens(self) -> list[tuple[int, Screen]]:
        return list(enumerate(self.snapshot.screens, 1))


class State(TypedDict, total=False):
    measured: list[dict[str, Any]]
    limits: list[str]
    related: list[dict[str, Any]]
    looks: list[dict[str, Any]]
    conclusion: dict[str, Any]
    report: dict[str, Any]


@logged_step("measure")
def measure(state: State, runtime: Runtime[Context]):
    items, notes, counts = checks.measure(runtime.context.snapshot, runtime.context.tokens)
    return {
        "measured": [i.model_dump(mode="json") for i in items],
        "limits": notes,
        "looks": [],
    }, counts | {"problems": len(items)}


@logged_step("gather_context")
def gather_context(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    queries = [ctx.title] + [
        " ".join([s.name, *(x.text or "" for x in s.layers)])[:600] for s in ctx.snapshot.screens
    ]
    found = knowledge.search(ctx.project_id, queries, limit=_MAX_RELATED)
    found = [p for p in found if p.score >= _MIN_SCORE]
    ids = {uuid.UUID(p.document_id) for p in found}
    with new_session() as db:
        titles = dict(db.execute(select(Document.id, Document.title).where(Document.id.in_(ids))).all())
    related = [
        {"title": titles[uuid.UUID(p.document_id)], **asdict(p)}
        for p in found
        if uuid.UUID(p.document_id) in titles
    ]
    return {"related": related}, {"passages": len(related)}


@logged_step("look")
def look(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    start = len(state["looks"]) * _GROUP
    group = ctx.screens[start : start + _GROUP]
    images = {n: ctx.load_image(s.image) for n, s in group if s.image}
    measured = [Item(**i) for i in state["measured"]]
    result, usage = ctx.engine.look(group, images, measured, _describe(ctx.tokens))
    return {"looks": [*state["looks"], result.model_dump(mode="json")]}, {"screens": len(group)} | usage


def _more_to_look_at(state: State, runtime: Runtime[Context]) -> str:
    return "look" if len(state["looks"]) * _GROUP < len(runtime.context.snapshot.screens) else "conclude"


@logged_step("conclude")
def conclude(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    related = [
        (r["title"], knowledge.Passage(**{k: v for k, v in r.items() if k != "title"}))
        for r in state["related"]
    ]
    notes, items = _so_far(state, ctx.snapshot)
    result, usage = ctx.engine.conclude(ctx.title, ctx.screens, notes, items, related)
    return {"conclusion": result.model_dump(mode="json")}, usage


@logged_step("assemble")
def assemble(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    notes, items = _so_far(state, ctx.snapshot)
    report = build_report(
        ctx.snapshot,
        items,
        notes,
        Conclusion(**state["conclusion"]),
        judged=not isinstance(ctx.engine, RulesEngine),
    )
    report.notes = state["limits"]
    report.sources = [
        Source(document_id=r["document_id"], title=r["title"], start=r["start"], end=r["end"])
        for r in state["related"]
    ]
    return {"report": report.model_dump(mode="json")}, {"score": report.score.total}


def _so_far(state: State, snapshot: Snapshot) -> tuple[list[ScreenNote], list[Item]]:
    looks = [Look(**v) for v in state["looks"]]
    items = [Item(**i) for i in state["measured"]]
    items += [_item(o, snapshot) for v in looks for o in v.observations]
    return [n for v in looks for n in v.screens if 1 <= n.screen <= len(snapshot.screens)], items


def _item(seen: Observation, snapshot: Snapshot) -> Item:
    places = [p for spot in seen.spots if (p := _locate(spot, snapshot))]
    return Item(
        section=Section(seen.area),
        title=seen.title,
        detail=seen.problem,
        severity=seen.severity,
        suggestion=seen.fix,
        standard=seen.standard,
        places=places,
        place_count=len(places),
    )


def _locate(spot: Spot, snapshot: Snapshot) -> Place | None:
    """Trust a layer id only if that layer exists. Otherwise fall back to the area, marked as approximate."""
    if not 1 <= spot.screen <= len(snapshot.screens):
        return None
    screen = snapshot.screens[spot.screen - 1]
    for layer in screen.layers:
        if layer.id == spot.layer_id:
            return checks.place(spot.screen, screen, layer)
    left, top, right, bottom = (
        min(max(v, 0), 1000) / 1000 for v in (spot.left, spot.top, spot.right, spot.bottom)
    )
    if right <= left or bottom <= top:
        return Place(screen=spot.screen)
    return Place(screen=spot.screen, box=(left, top, right - left, bottom - top), approximate=True)


def build_report(
    snapshot: Snapshot, found: list[Item], notes: list[ScreenNote], conclusion: Conclusion, judged: bool
) -> DesignReport:
    count = len(snapshot.screens)

    def on(numbers: list[int]) -> dict[str, Any]:
        valid = sorted({n for n in numbers if 1 <= n <= count})
        return {"places": [Place(screen=n) for n in valid], "place_count": len(valid)}

    items = list(found)
    for m in conclusion.missing_states:
        items.append(
            Item(section=Section.missing, title=m.title, detail=m.reason, severity=m.severity,
                 suggestion=m.design, category=m.state, **on(m.screens))
        )  # fmt: skip
    for p in conclusion.missing_parts:
        items.append(
            Item(
                section=Section.missing, title=p.title, detail=p.reason, severity=p.severity, **on(p.screens)
            )
        )
    for t in conclusion.test_cases:
        items.append(
            Item(section=Section.tests, title=t.title, category=t.category, preconditions=t.preconditions,
                 steps=t.steps, expected=t.expected, **on(t.screens))
        )  # fmt: skip
    for k in conclusion.checklist:
        items.append(Item(section=Section.checklist, title=k.task, **on(k.screens)))

    items.sort(key=lambda i: (list(Section).index(i.section), _RANK[i.severity]))
    numbers = dict.fromkeys(Section, 0)
    for item in items:
        numbers[item.section] += 1
        item.id = f"{_PREFIX[item.section]}-{numbers[item.section]}"

    purposes = {n.screen: n.purpose for n in notes}
    return DesignReport(
        summary=conclusion.summary,
        score=score(items, set() if judged else {Section.layout}),
        screens=[
            ReportScreen(
                number=n,
                name=s.name,
                page=s.page,
                width=s.width,
                height=s.height,
                image=s.image,
                purpose=purposes.get(n, ""),
            )
            for n, s in enumerate(snapshot.screens, 1)
        ],
        states=_coverage(notes, conclusion),
        items=items,
    )


def _coverage(notes: list[ScreenNote], conclusion: Conclusion) -> list[StateCoverage]:
    missing = {m.state for m in conclusion.missing_states}
    result = []
    for state in ScreenState:
        shown = sorted({n.screen for n in notes if state in n.states})
        status = "missing" if state in missing else "shown" if shown else "not_needed"
        result.append(StateCoverage(state=state, status=status, screens=shown))
    return result


def _describe(tokens: Tokens | None) -> str:
    if tokens is None:
        return "(none was provided)"
    lines = [f"{name}: {value}" for name, value in list(tokens.colors.items())[:200]]
    for label, values in (
        ("Font families", tokens.families),
        ("Font sizes in px", tokens.font_sizes),
        ("Spacing in px", tokens.spacing),
        ("Corner radii in px", tokens.radii),
    ):
        if values:
            lines.append(f"{label}: {', '.join(v if isinstance(v, str) else f'{v:g}' for v in values)}")
    return "\n".join(lines)


def build_graph(checkpointer):
    graph = StateGraph(State, context_schema=Context)
    for node in (measure, gather_context, look, conclude, assemble):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "measure")
    graph.add_edge("measure", "gather_context")
    graph.add_edge("gather_context", "look")
    graph.add_conditional_edges("look", _more_to_look_at, ["look", "conclude"])
    graph.add_edge("conclude", "assemble")
    graph.add_edge("assemble", END)
    return graph.compile(checkpointer=checkpointer)
