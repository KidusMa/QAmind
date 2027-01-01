"""Release Sign-off Agent.

collect -> decide

Before it, app/tasks.py can have the other agents run again, one after the other, so that the evidence is new.
"""

import uuid
from dataclasses import dataclass
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from app import release
from app.agents.sign_off import evidence, rules
from app.agents.sign_off.schema import Evidence, Gates
from app.agents.steps import logged_step
from app.db import new_session


@dataclass
class Context:
    analysis_id: uuid.UUID
    project_id: uuid.UUID
    gates: Gates


class State(TypedDict, total=False):
    evidence: list[dict[str, Any]]
    accepted: list[str]
    change: str | None
    bar: dict[str, Any]
    report: dict[str, Any]


@logged_step("collect")
def collect(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    with new_session() as db:
        found = evidence.collect(db, ctx.project_id, ctx.gates)
        gate = release.gate_of(db, ctx.project_id)
        bar = {"pass_rate": gate.pass_rate, "bug_severity": gate.severity}
    update = {
        "evidence": [e.model_dump() for e in found.evidence],
        "accepted": found.accepted,
        "change": found.change,
        "bar": bar,
    }
    return update, {"areas": sum(e.state != "missing" for e in found.evidence)}


@logged_step("decide")
def decide(state: State, runtime: Runtime[Context]):
    report = rules.decide(
        [Evidence(**e) for e in state["evidence"]],
        runtime.context.gates,
        accepted=state["accepted"],
        change=state["change"],
        **state["bar"],
    )
    facts = {"blockers": len(report.blockers), "conditions": len(report.conditions)}
    return {"report": report.model_dump(mode="json")}, facts


def build_graph(checkpointer):
    graph = StateGraph(State, context_schema=Context)
    graph.add_node("collect", collect)
    graph.add_node("decide", decide)
    graph.add_edge(START, "collect")
    graph.add_edge("collect", "decide")
    graph.add_edge("decide", END)
    return graph.compile(checkpointer=checkpointer)
