"""Regression Planning Agent, with the risk analysis of the change.

read_change -> gather_context -> impact -> prioritize
"""

import uuid
from dataclasses import asdict, dataclass
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from sqlalchemy import select

from app import knowledge, llm
from app.agents.regression import diff, prompts, rules
from app.agents.regression.schema import Candidate, Impact, Plan
from app.agents.steps import logged_step
from app.db import new_session
from app.models import Document

_MIN_SCORE = 0.5
_MAX_TESTS = 500  # that the model gets to choose from


@dataclass
class Context:
    analysis_id: uuid.UUID
    project_id: uuid.UUID
    title: str
    files: list[diff.File]
    tests: list[Candidate]
    use_model: bool


class State(TypedDict, total=False):
    dependencies: list[dict[str, Any]]
    related: list[dict[str, Any]]
    impact: dict[str, Any] | None
    notes: list[str]
    plan: dict[str, Any]


@logged_step("read_change")
def read_change(state: State, runtime: Runtime[Context]):
    files = runtime.context.files
    facts = {"files": len(files), "lines": sum(f.added + f.removed for f in files)}
    return {"dependencies": diff.dependencies(files), "notes": []}, facts


@logged_step("gather_context")
def gather_context(state: State, runtime: Runtime[Context]):
    ctx, related = runtime.context, []
    code = [f for f in ctx.files if f.kind not in {"docs", "tests", "dependencies"}]
    if ctx.use_model and code:
        queries = [ctx.title, *(" ".join(rules.words(f"{f.path} {' '.join(f.places)}")) for f in code[:20])]
        found = knowledge.search(ctx.project_id, [q[:400] for q in queries if q.strip()], limit=8)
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


@logged_step("impact")
def impact(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    if not ctx.use_model:
        return {"impact": None}, {}
    shown, left_out = prompts.show_diff(ctx.files)
    notes = []
    if left_out:
        notes.append(
            f"The change is large. The AI model saw {len(left_out)} of the files only in part or by name: "
            f"{', '.join(left_out[:5])}{' and others' if len(left_out) > 5 else ''}."
        )
    tests = ctx.tests
    if len(tests) > _MAX_TESTS:
        scores = rules.score_tests(ctx.files, tests)
        tests = sorted(tests, key=lambda t: -scores[t.number][0])[:_MAX_TESTS]
        notes.append(f"The AI model chose from the {_MAX_TESTS} tests that are closest to the change.")
    reply, usage = llm.ask(
        Impact, prompts.IMPACT, prompts.impact_input(ctx.title, shown, tests, state["related"])
    )
    return {"impact": reply.model_dump(mode="json"), "notes": notes}, usage


@logged_step("prioritize")
def prioritize(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    seen = Impact(**state["impact"]) if state["impact"] else None
    scores = rules.score_tests(ctx.files, ctx.tests)
    if seen:
        picks = {p.test: p for p in seen.tests}
        for number, (score, reasons) in scores.items():
            history = [r for r in reasons if r.startswith("Failed before when")]
            if pick := picks.get(number):
                relevance = min(max(pick.relevance, 0), 100)
                mixed = round(0.75 * relevance + 0.25 * score)
                scores[number] = (max(mixed, 50) if history else mixed, [pick.reason, *history])
            else:  # the model read the code, so shared words count for less than its judgement
                scores[number] = (score if history else score // 2, reasons)
    risk = rules.risk_of(ctx.files, state["dependencies"], ctx.tests, seen.risks if seen else [])
    code_changed = any(f.kind not in {"docs", "tests"} for f in ctx.files)
    paths = {f.path for f in ctx.files}
    if seen:
        areas = [a.model_copy(update={"files": [p for p in a.files if p in paths]}) for a in seen.areas]
    else:
        areas = rules.areas_of(ctx.files)
    tests = rules.prioritize(ctx.tests, scores, risk, code_changed)
    notes = list(state["notes"])
    if not ctx.tests:
        notes.append("This project has no tests yet, so there is nothing to choose from.")
    elif code_changed and not any(t.level == "must" for t in tests):
        notes.append(
            "No test is clearly about this change. Look through the list yourself, or run everything."
        )
    plan = Plan(
        summary=seen.summary if seen else _summary(ctx.files),
        risk=risk,
        areas=areas,
        dependencies=state["dependencies"],
        tests=tests,
        gaps=seen.gaps if seen else rules.gaps_of(ctx.files, ctx.tests),
        notes=notes,
    )
    chosen = sum(t.level != "optional" for t in tests)
    return {"plan": plan.model_dump(mode="json")}, {"chosen": chosen, "score": risk.score}


def _summary(files: list[diff.File]) -> str:
    added, removed = sum(f.added for f in files), sum(f.removed for f in files)
    count = f"{len(files)} file{'' if len(files) == 1 else 's'}"
    return f"This change touches {count}. Lines added: {added:,}, removed: {removed:,}."


def build_graph(checkpointer):
    graph = StateGraph(State, context_schema=Context)
    nodes = (read_change, gather_context, impact, prioritize)
    previous = START
    for node in nodes:
        graph.add_node(node.__name__, node)
        graph.add_edge(previous, node.__name__)
        previous = node.__name__
    graph.add_edge(previous, END)
    return graph.compile(checkpointer=checkpointer)
