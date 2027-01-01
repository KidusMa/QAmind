"""Performance Testing Agent.

prepare -> measure -> analyze -> advise
"""

import json
import logging
import os
import signal
import subprocess
import sys
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from threading import Thread
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from app import llm
from app.agents.performance import prompts, rules
from app.agents.performance.schema import (
    Advice,
    Kind,
    Limits,
    Load,
    Measured,
    PerformanceReport,
    Plan,
)
from app.agents.steps import logged_step
from app.errors import PermanentError
from app.testing import execute
from app.testing.script import ApiScript, variables_in

log = logging.getLogger(__name__)
MAX_REQUESTS = 40
_GRACE = 45  # seconds that the load generator may take longer than planned


@dataclass
class Context:
    analysis_id: uuid.UUID
    project_id: uuid.UUID
    kind: Kind
    users: int
    seconds: int
    most_users: int
    pause_ms: int
    tests: list[tuple[int, str, ApiScript]]  # number, title and request
    pages: list[str]
    target: execute.Target
    metrics_url: str | None
    limits: Limits
    use_model: bool
    # Told how far it is, about once a second. Raises when someone stopped the test.
    progress: Callable[[dict[str, Any]], None] = field(default=lambda _: None)


class State(TypedDict, total=False):
    notes: list[str]
    measured: dict[str, Any]
    report: dict[str, Any]


def requests_of(ctx: Context) -> tuple[list[Load], list[str]]:
    """The mix that every user goes through, and what had to be left out."""
    found, notes, missing = [], [], set()
    for number, _, script in ctx.tests:
        if unknown := variables_in(script) - ctx.target.variables.keys():
            missing |= unknown
            continue
        ready = execute.prepare(script, ctx.target)
        found.append(
            Load(
                name=f"{script.method} {script.path.partition('?')[0]} (TC-{number})",
                method=script.method,
                url=ready.url,
                headers=ready.headers,
                body=ready.content.decode() if ready.content else None,
                ok=script.expect.status,
            )
        )
    if ctx.target.app_url:
        pages = execute.Target(None, ctx.target.app_url, ctx.target.variables)
        for path in ctx.pages:
            ready = execute.prepare(ApiScript(method="GET", path=path), pages)
            found.append(Load(name=f"Page {path}", method="GET", url=ready.url, headers=ready.headers))
    elif ctx.pages:
        notes.append("Pages were left out, because the project has no address of the application.")
    if missing:
        names = ", ".join(sorted(missing))
        notes.append(f"Some tests were left out, because these variables have no value: {names}.")
    if len(found) > MAX_REQUESTS:
        notes.append(f"The mix has the first {MAX_REQUESTS} of {len(found)} requests.")
    if not found:
        raise PermanentError(" ".join(["There is nothing to send.", *notes]))
    return found[:MAX_REQUESTS], notes


@logged_step("prepare")
def prepare(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    try:
        requests, notes = requests_of(ctx)
    except execute.Blocked as exc:
        raise PermanentError(str(exc)) from None
    return {"notes": notes}, {"operations": len(requests)}


@logged_step("measure")
def measure(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    requests, _ = requests_of(ctx)
    plan = Plan(
        requests=requests,
        stages=rules.stages_for(ctx.kind, ctx.users, ctx.seconds, ctx.most_users),
        pause_ms=ctx.pause_ms,
        limits=ctx.limits,
        stop_when_broken=ctx.kind == "stress",
        metrics_url=execute.real_address(ctx.metrics_url) if ctx.metrics_url else None,
    )
    measured = generate(plan, ctx.progress)
    sent = sum(s.stats.count for s in measured.stages)
    if not any(n for s in measured.stages for status, n in s.statuses.items() if status.isdigit()):
        raise PermanentError(
            "The application did not answer a single request. Check that it runs at the address in the project."
        )
    return {"measured": measured.model_dump()}, {"requests": sent}


def generate(plan: Plan, progress: Callable[[dict[str, Any]], None]) -> Measured:
    """Run the load generator, and stop it when `progress` raises or it takes too long."""
    process = subprocess.Popen(
        [sys.executable, "-m", "app.agents.performance.load"],
        cwd=Path(__file__).parents[3],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    lines: list[dict[str, Any]] = []
    errors: list[str] = []

    def read() -> None:
        assert process.stdout
        for line in process.stdout:
            lines.append(json.loads(line))

    def read_errors() -> None:
        assert process.stderr
        errors.append(process.stderr.read()[-2000:])

    readers = [Thread(target=read, daemon=True), Thread(target=read_errors, daemon=True)]
    for reader in readers:
        reader.start()
    deadline = time.monotonic() + sum(s.seconds for s in plan.stages) + _GRACE
    try:
        assert process.stdin
        process.stdin.write(plan.model_dump_json())  # not as an argument, which others on the machine can see
        process.stdin.close()
        while process.poll() is None:
            if time.monotonic() > deadline:
                raise PermanentError("The load test did not end in time, so QAMind stopped it.")
            if lines and "result" not in lines[-1]:
                progress(lines[-1])
            time.sleep(0.5)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
    for reader in readers:
        reader.join(5)
    if process.returncode or not lines or "result" not in lines[-1]:
        log.error("load generator ended with %s: %s", process.returncode, "".join(errors))
        raise PermanentError("The load generator broke down. See the worker's log.")
    return Measured(**lines[-1]["result"])


@logged_step("analyze")
def analyze(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    report = rules.report(ctx.kind, Measured(**state["measured"]), ctx.limits, ctx.users)
    report.notes = [*state["notes"], *report.notes]
    return {"report": report.model_dump(mode="json")}, {"findings": len(report.findings)}


@logged_step("advise")
def advise(state: State, runtime: Runtime[Context]):
    """A model can say more than the fixed advice. The numbers and the verdict stay as they were measured."""
    if not runtime.context.use_model:
        return {}, {}
    report = PerformanceReport(**state["report"])
    advice, usage = llm.ask(Advice, prompts.ADVISE, prompts.advise_input(report))
    for tip in advice.tips:
        if 1 <= tip.finding <= len(report.findings) and tip.recommendation.strip():
            report.findings[tip.finding - 1].recommendation = tip.recommendation.strip()
    report.summary = f"{report.summary} {advice.summary}".strip()
    return {"report": report.model_dump(mode="json")}, usage


def build_graph(checkpointer):
    graph = StateGraph(State, context_schema=Context)
    previous = START
    for node in (prepare, measure, analyze, advise):
        graph.add_node(node.__name__, node)
        graph.add_edge(previous, node.__name__)
        previous = node.__name__
    graph.add_edge(previous, END)
    return graph.compile(checkpointer=checkpointer)
