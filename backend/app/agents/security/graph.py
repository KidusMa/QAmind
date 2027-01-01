"""Security Testing Agent.

read_code -> find_secrets -> check_packages -> review_code -> probe -> assemble

The code itself is never part of the state, because the state is kept in the database between the steps.
"""

import logging
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, TypedDict

import httpx2
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from app import llm
from app.agents.findings import ORDER, Finding, in_order
from app.agents.requirements.grounding import SourceText
from app.agents.security import code, packages, prompts, secrets
from app.agents.security.probe import Probe
from app.agents.security.schema import OWASP, Category, Check, CodeReview, SecurityReport
from app.agents.security.source import SourceFile, is_test
from app.agents.steps import logged_step
from app.errors import PermanentError
from app.testing import execute
from app.testing.openapi import Operation

log = logging.getLogger(__name__)
_MAX_CODE = 300_000  # characters that a model reads at once
_MAX_FILE = 40_000
_MAX_FINDINGS = 300


@dataclass
class Context:
    analysis_id: uuid.UUID
    project_id: uuid.UUID
    files: list[SourceFile]
    partial: bool
    look_up: bool  # ask osv.dev about the packages
    probe: bool
    include_changes: bool
    target: execute.Target
    operations: list[Operation]
    notes: list[str]
    use_model: bool
    progress: Callable[[dict[str, Any]], None] = field(default=lambda _: None)


class State(TypedDict, total=False):
    findings: list[dict[str, Any]]
    checks: list[dict[str, Any]]
    notes: list[str]
    packages: int
    requests: int
    report: dict[str, Any]


def _add(state: State, findings: list[Finding], checks: list[Check], notes: list[str] | None = None) -> State:
    return {
        "findings": [*state["findings"], *(f.model_dump() for f in findings)],
        "checks": [*state["checks"], *(c.model_dump() for c in checks)],
        "notes": [*state["notes"], *(notes or [])],
    }


NO_CODE = "Scan a ZIP file of the code, or a change, to check this."


@logged_step("read_code")
def read_code(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    start: State = {"findings": [], "checks": [], "notes": list(ctx.notes), "packages": 0, "requests": 0}
    return start, {"files": len(ctx.files)}


@logged_step("find_secrets")
def find_secrets(state: State, runtime: Runtime[Context]):
    files = runtime.context.files
    found = secrets.find(files)
    check = Check(
        title="No passwords or keys in the code",
        category="A07",
        state="problem" if found else "ok" if files else "not_checked",
        detail=f"Searched {len(files):,} files." if files else NO_CODE,
    )
    return _add(state, found, [check]), {"problems": len(found)}


@logged_step("check_packages")
def check_packages(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    listed, loose, notes = packages.read(ctx.files)
    known: list[Finding] = []
    title = "No packages with known vulnerabilities"
    if not ctx.files:
        check = Check(title=title, category="A03", state="not_checked", detail=NO_CODE)
    elif not listed:
        why = (
            "A change shows only parts of a file."
            if ctx.partial
            else "No file names packages with exact versions."
        )
        check = Check(title=title, category="A03", state="not_checked", detail=why)
    elif not ctx.look_up:
        check = Check(
            title=title,
            category="A03",
            state="not_checked",
            detail=f"{len(listed):,} packages were found, but not looked up. Allow the search at osv.dev for that.",
        )
    else:
        try:
            known, more = packages.look_up(listed)
            notes += more
            check = Check(
                title=title,
                category="A03",
                state="problem" if known else "ok",
                detail=f"Looked up {len(listed):,} packages at osv.dev.",
            )
        except (httpx2.HTTPError, ValueError, KeyError) as exc:
            log.warning("osv.dev: %s", exc)
            detail = "osv.dev could not be reached. Try the scan again."
            check = Check(title=title, category="A03", state="not_checked", detail=detail)
    pinned = Check(
        title="Every build gets the same packages",
        category="A03",
        state="problem" if loose else "ok" if ctx.files and not ctx.partial else "not_checked",
        detail="Looked for lock files and exact versions." if ctx.files and not ctx.partial else NO_CODE,
    )
    update = _add(state, [*loose, *known], [check, pinned], notes) | {"packages": len(listed)}
    return update, {"packages": len(listed), "problems": len(known) + len(loose)}


# What the patterns can find, per category. The others need a person.
_IN_CODE = {
    "A01": "Requests of others, paths and redirects in the code",
    "A02": "Risky settings in the code",
    "A04": "Encryption, hashes and certificates in the code",
    "A05": "Injection in the code",
    "A07": "Tokens in the code",
    "A08": "Untrusted data and build steps in the code",
    "A09": "Secrets in logs",
    "A10": "Errors in the code",
}


@logged_step("review_code")
def review_code(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    found, notes = code.find(ctx.files)
    usage: dict[str, int] = {}
    if ctx.use_model and any(code.is_code(f) for f in ctx.files):
        more, note, usage = _ask(ctx, found)
        found += more
        notes += note
    readable = sum(code.is_code(f) for f in ctx.files)
    hit = {f.category for f in found}
    checks = [
        Check(
            title=title,
            category=category,
            state="problem" if category in hit else "ok" if readable else "not_checked",
            detail=f"Looked for known patterns in {readable:,} files of code." if readable else NO_CODE,
        )
        for category, title in _IN_CODE.items()
    ]
    if "A06" in hit:
        checks.append(Check(title="Design weaknesses in the code", category="A06", state="problem"))
    return _add(state, found, checks, notes), {"problems": len(found)} | usage


def _ask(ctx: Context, known: list[Finding]) -> tuple[list[Finding], list[str], dict[str, int]]:
    """What a model sees that patterns can't. Quotes that aren't in the code are thrown away with their finding."""
    chosen, used, left = [], 0, 0
    flagged = Counter(f.place.partition(":")[0] for f in known)
    for f in sorted(
        (f for f in ctx.files if code.is_code(f) and not is_test(f.path)), key=lambda f: -flagged[f.path]
    ):
        text = secrets.mask(f.text)[:_MAX_FILE]
        if used + len(text) > _MAX_CODE:
            left += 1
            continue
        used += len(text)
        chosen.append((f.path, text))
    listed = [f"{f.title}, {f.place}" for f in known]
    review, usage = llm.ask(CodeReview, prompts.REVIEW, prompts.review_input(chosen, listed))
    texts, files = dict(chosen), {f.path: f for f in ctx.files}
    found = []
    for p in review.problems:
        span = SourceText(texts[p.file]).find(p.quote) if p.file in texts and p.quote.strip() else None
        if span is None:
            continue
        line = texts[p.file].count("\n", 0, span[0]) + 1
        found.append(
            Finding(
                title=p.title,
                detail=p.detail,
                severity=p.severity,
                category=p.owasp,
                weakness=p.cwe,
                place=files[p.file].place(line),
                evidence=p.quote.strip()[:300],
                recommendation=p.recommendation,
                source="model",
                part="code",
            )
        )
    notes = [f"The AI model did not read {left} files, because the code is large."] if left else []
    return found, notes, usage


@logged_step("probe")
def probe(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    if not ctx.probe:
        why = "This scan did not include the running application."
        titles = [
            ("Sign-in is required", "A01"),
            ("People can't open the data of others", "A01"),
            ("Security headers and cookies", "A02"),
            ("Encryption of the connection", "A04"),
            ("Input is treated as text", "A05"),
            ("Wrong tokens are refused", "A07"),
            ("Errors don't show how it is built", "A10"),
        ]
        checks = [Check(title=t, category=c, state="not_checked", detail=why) for t, c in titles]
        return _add(state, [], checks), {}
    work = Probe(ctx.target, ctx.operations, ctx.include_changes, ctx.progress)
    try:
        work.run()
    except execute.Blocked as exc:
        raise PermanentError(str(exc)) from None
    update = _add(state, work.findings, work.checks, work.notes) | {"requests": work.sent}
    return update, {"requests": work.sent, "problems": len(work.findings)}


@logged_step("assemble")
def assemble(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    findings = in_order([Finding(**f) for f in state["findings"]])
    notes = list(state["notes"])
    if len(findings) > _MAX_FINDINGS:
        notes.append(f"{len(findings)} problems were found. The worst {_MAX_FINDINGS} are kept.")
    checks = [Check(**c) for c in state["checks"]]
    checks += [
        Check(
            title="Limits against abuse, and safe business rules",
            category="A06",
            state="not_checked",
            detail="Fixed checks can't judge a design. Go through the risks in the requirement analysis with your team.",
        ),
        Check(
            title="Attacks are noticed",
            category="A09",
            state="not_checked",
            detail="Ask who gets an alert when many sign-ins fail, and try it.",
        ),
    ]
    counts = Counter(f.severity for f in findings)
    looked = [("secrets", ctx.files), ("code", ctx.files), ("probe", ctx.probe and state["requests"])]
    parts = [name for name, on in looked if on]
    if ctx.files and any(c.title.startswith("No packages") and c.state != "not_checked" for c in checks):
        parts.append("packages")
    report = SecurityReport(
        summary=_summary(counts, checks),
        parts=parts,  # type: ignore[arg-type]
        partial=ctx.partial,
        counts={s: counts.get(s, 0) for s in ORDER},
        findings=findings[:_MAX_FINDINGS],
        owasp=_categories(findings, checks),
        files=len(ctx.files),
        packages=state["packages"],
        requests=state["requests"],
        notes=notes,
    )
    return {"report": report.model_dump(mode="json")}, {"findings": len(findings)}


def _summary(counts: Counter, checks: list[Check]) -> str:
    found = [f"{counts[s]} {s}" for s in ORDER[:4] if counts[s]]
    done = sum(c.state != "not_checked" for c in checks)
    start = f"Found {', '.join(found)}." if found else "No problem was found."
    return f"{start} {done} of {len(checks)} checks could be carried out."


def _categories(findings: list[Finding], checks: list[Check]) -> list[Category]:
    result = []
    for number, name in OWASP.items():
        own = [c for c in checks if c.category == number]
        count = sum(f.category == number for f in findings)
        states = {c.state for c in own}
        state = "problem" if count else "ok" if "ok" in states else "not_checked"
        result.append(Category(code=number, name=name, state=state, findings=count, checks=own))
    return result


def build_graph(checkpointer):
    graph = StateGraph(State, context_schema=Context)
    previous = START
    for node in (read_code, find_secrets, check_packages, review_code, probe, assemble):
        graph.add_node(node.__name__, node)
        graph.add_edge(previous, node.__name__)
        previous = node.__name__
    graph.add_edge(previous, END)
    return graph.compile(checkpointer=checkpointer)
