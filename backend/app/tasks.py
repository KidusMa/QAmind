"""Background work. Run with `dramatiq app.tasks`.

The database row is the source of truth and a message only carries its id, so running a message twice is safe.
"""

import logging
import time
import uuid

import dramatiq
from langgraph.checkpoint.postgres import PostgresSaver
from pydantic import TypeAdapter
from sqlalchemy import and_, delete, func, select, update

from app import assessments, bugs, changes, figma, knowledge, learning, storage
from app.agents.api_tests import graph as api_tests_graph
from app.agents.design import engines as design_engines
from app.agents.design import graph as design_graph
from app.agents.design.schema import DesignReport
from app.agents.design.snapshot import Snapshot
from app.agents.design.tokens import Tokens
from app.agents.failures import evidence
from app.agents.failures import graph as failures_graph
from app.agents.performance import graph as performance_graph
from app.agents.performance.schema import Limits
from app.agents.reading import Reader
from app.agents.regression import diff
from app.agents.regression import graph as regression_graph
from app.agents.requirements import engines
from app.agents.requirements import graph as requirements_graph
from app.agents.requirements.schema import Report
from app.agents.requirements.schema import Section as RequirementSection
from app.agents.security import graph as security_graph
from app.agents.security import source
from app.agents.sign_off import graph as sign_off_graph
from app.agents.test_cases import adapt, more
from app.agents.test_cases import graph as test_cases_graph
from app.agents.test_cases import rules as test_case_rules
from app.agents.test_cases.style import Style, title_key
from app.config import get_settings
from app.db import new_session
from app.errors import PermanentError
from app.logs import configure_logging
from app.models import (
    Agent,
    AgentStep,
    Analysis,
    Assessment,
    Change,
    Design,
    DesignSettings,
    Document,
    JobStatus,
    Outcome,
    Project,
    RunStatus,
    TestCase,
    TestResult,
    TestRun,
    Tracker,
    now,
)
from app.parsing import extract_text
from app.queue import broker  # noqa: F401  (actors register on it)
from app.security import decrypt
from app.splitting import LIMIT, Part, split_document
from app.testing.samples import Sample
from app.testing.script import ApiScript, Script

log = logging.getLogger(__name__)
configure_logging()

_GAVE_UP = "This failed after several attempts. Check that the services are running, then try again."
_RETRY = {"max_retries": 3, "min_backoff": 2_000, "max_backoff": 60_000}


def _claim(db, model, row_id: str):
    row = db.get(model, uuid.UUID(row_id), with_for_update=True)
    if row is None or row.status in (JobStatus.ready, JobStatus.failed):
        return None
    row.status = JobStatus.running
    db.commit()
    return row


@dramatiq.actor
def give_up(message: dict, error: dict) -> None:
    model = {"ingest_document": Document, "import_design": Design}.get(message["actor_name"], Analysis)
    log.error("%s gave up: %s", message["actor_name"], error)
    with new_session() as db:
        db.execute(
            update(model)
            .where(model.id == uuid.UUID(message["args"][0]), model.status != JobStatus.ready)
            .values(status=JobStatus.failed, error=_GAVE_UP)
        )
        if model is Design:  # an earlier import is still usable
            db.execute(
                update(Design)
                .where(Design.id == uuid.UUID(message["args"][0]), Design.imports > 0)
                .values(status=JobStatus.ready)
            )
        if model is Analysis:
            db.execute(
                update(AgentStep)
                .where(
                    AgentStep.analysis_id == uuid.UUID(message["args"][0]),
                    AgentStep.status == JobStatus.running,
                )
                .values(status=JobStatus.failed)
            )
        db.commit()
    if model is Analysis:
        with new_session() as db:
            analysis = db.get(Analysis, uuid.UUID(message["args"][0]))
            if analysis and analysis.assessment_id:
                assessments.forget_code(db.get_one(Assessment, analysis.assessment_id))
        with _checkpoints() as saver:
            saver.delete_thread(message["args"][0])


@dramatiq.actor(time_limit=10 * 60_000, on_retry_exhausted="give_up", **_RETRY)
def ingest_document(document_id: str) -> None:
    with new_session() as db:
        document = _claim(db, Document, document_id)
        if document is None:
            return
        try:
            text = extract_text(storage.get(document.storage_key), document.file_type)
            parts = _split(document, text)
            chunks = knowledge.index(document.project_id, document.id, text)
        except PermanentError as exc:
            values = {"status": JobStatus.failed, "error": str(exc)}
        else:
            values = {
                "status": JobStatus.ready,
                "text": text,
                "chunk_count": chunks,
                "parts": [p.model_dump() for p in parts] or None,
                "part_count": len(parts),
                "error": None,
            }
        updated = db.execute(update(Document).where(Document.id == document.id).values(**values))
        db.commit()
        if updated.rowcount == 0:  # deleted while this was running
            knowledge.remove(document.id)


def _split(document: Document, text: str) -> list[Part]:
    limit = min(LIMIT, get_settings().max_analysis_chars)
    return split_document(
        text, document.title, document_id=str(document.id), file_type=document.file_type, limit=limit
    )


def document_parts(document: Document) -> list[Part]:
    """The parts of a long document, in order. A document that can be read at once has none."""
    if document.parts:
        parts = [Part(**p) for p in document.parts]
        if all(p.character_count < get_settings().max_analysis_chars for p in parts):
            return parts
    # Added before QAMind split documents, or with a higher limit.
    return _split(document, document.text or "")


def _reader(document: Document, in_parts: bool = True) -> Reader:
    """In one piece if the model has room for that, which finds more than looking at each part by itself."""
    text = document.text or ""
    reader = Reader.whole(document.title, text, document.file_type)
    if in_parts and len(text) > get_settings().max_analysis_chars:
        reader.spans = [(p.start, p.end) for p in document_parts(document)]
    return reader


@dramatiq.actor(time_limit=25 * 60_000, on_retry_exhausted="give_up", **_RETRY)
def analyze_requirements(analysis_id: str) -> None:
    with new_session() as db:
        analysis = _claim(db, Analysis, analysis_id)
        if analysis is None:
            return
        document = db.get(Document, analysis.document_id)
        engine = engines.by_name(analysis.engine)
        context = requirements_graph.Context(
            analysis_id=analysis.id,
            project_id=analysis.project_id,
            document_id=document.id,
            reader=_reader(document, engine.reads_parts),
            engine=engine,
        )
        values: dict = {}
        try:
            state = _run_graph(requirements_graph.build_graph, context, pause_after=12 * 60_000)
            values |= {"status": JobStatus.ready, "result": state["report"], "error": None}
        except _Paused:
            analyze_requirements.send(analysis_id)
            return
        except PermanentError as exc:
            values |= {"status": JobStatus.failed, "error": str(exc)}
        values["finished_at"] = now()
        db.execute(update(Analysis).where(Analysis.id == analysis.id).values(**values))
        db.commit()


@dramatiq.actor(time_limit=15 * 60_000, on_retry_exhausted="give_up", **_RETRY)
def import_design(design_id: str) -> None:
    with new_session() as db:
        design = _claim(db, Design, design_id)
        if design is None:
            return
        try:
            settings = db.get(DesignSettings, design.project_id)
            token = decrypt(settings.figma_token) if settings and settings.figma_token else None
            if token is None:
                raise PermanentError(
                    "There is no Figma access token. An owner can add one on the Designs page."
                )
            db.commit()  # don't hold a database connection while Figma works
            snapshot, pictures = figma.fetch(figma.parse_link(design.figma_url or ""), token)
            values = save_design(design, snapshot, pictures)
        except PermanentError as exc:
            # A failed refresh keeps the earlier import, so say what happened and leave it usable.
            values = {"status": JobStatus.ready if design.imports else JobStatus.failed, "error": str(exc)}
        updated = db.execute(update(Design).where(Design.id == design.id).values(**values))
        db.commit()
        if updated.rowcount == 0:  # deleted while this was running
            storage.delete_folder(design.folder)


def save_design(design: Design, snapshot: Snapshot, pictures: list[bytes | None]) -> dict:
    """Store an import and return the new values of the design's row."""
    number = design.imports + 1
    for n, (screen, picture) in enumerate(zip(snapshot.screens, pictures, strict=True), 1):
        if picture:
            screen.image = f"{number}/{n}"
            storage.put(design.folder + screen.image, picture)
    storage.put(f"{design.folder}{number}/snapshot.json", snapshot.model_dump_json().encode())
    return {
        "status": JobStatus.ready,
        "error": None,
        "imports": number,
        "screen_count": len(snapshot.screens),
        "imported_at": now(),
    }


@dramatiq.actor(time_limit=40 * 60_000, on_retry_exhausted="give_up", **_RETRY)
def review_design(analysis_id: str) -> None:
    with new_session() as db:
        analysis = _claim(db, Analysis, analysis_id)
        if analysis is None:
            return
        design = db.get_one(Design, analysis.design_id)
        settings = db.get(DesignSettings, design.project_id)
        folder = design.folder
        context = design_graph.Context(
            analysis_id=analysis.id,
            project_id=design.project_id,
            title=design.title,
            snapshot=Snapshot.model_validate_json(storage.get(f"{folder}{design.imports}/snapshot.json")),
            tokens=Tokens(**settings.tokens) if settings and settings.tokens else None,
            load_image=lambda name: storage.get(folder + name),
            engine=design_engines.by_name(analysis.engine),
        )
        db.commit()  # don't hold a database connection while the model works
        values: dict = {}
        try:
            result = _run_graph(design_graph.build_graph, context)["report"]
            values |= {"status": JobStatus.ready, "result": result, "error": None}
        except PermanentError as exc:
            values |= {"status": JobStatus.failed, "error": str(exc)}
        db.execute(update(Analysis).where(Analysis.id == analysis.id).values(**values, finished_at=now()))
        db.commit()


@dramatiq.actor(time_limit=40 * 60_000, on_retry_exhausted="give_up", **_RETRY)
def generate_tests(analysis_id: str) -> None:
    """Both generators: test cases from requirements or a design, and API tests from an API description."""
    with new_session() as db:
        analysis = _claim(db, Analysis, analysis_id)
        if analysis is None:
            return
        try:
            if analysis.agent == Agent.api_tests:
                build, context = api_tests_graph.build_graph, _api_context(db, analysis)
            else:
                build, context = test_cases_graph.build_graph, _case_context(db, analysis)
            db.commit()  # don't hold a database connection while the model works
            state = _run_graph(build, context, pause_after=20 * 60_000)
            result = save_cases(db, analysis, state["drafts"]) | {"notes": state["notes"]}
            result["samples"] = state.get("samples", 0)
            values = {"status": JobStatus.ready, "result": result, "error": None}
        except _Paused:
            generate_tests.send(analysis_id)
            return
        except PermanentError as exc:
            values = {"status": JobStatus.failed, "error": str(exc)}
        db.execute(update(Analysis).where(Analysis.id == analysis.id).values(**values, finished_at=now()))
        db.commit()


def _api_context(db, analysis: Analysis) -> api_tests_graph.Context:
    document = db.get_one(Document, analysis.document_id)
    return api_tests_graph.Context(
        analysis_id=analysis.id,
        project_id=analysis.project_id,
        document_id=document.id,
        text=document.text or "",
        use_model=analysis.engine != engines.RULES_ENGINE,
    )


def _latest_report(db, agent: Agent, **subject) -> dict | None:
    query = select(Analysis.result).filter_by(agent=agent, status=JobStatus.ready, **subject)
    return db.scalar(query.order_by(Analysis.created_at.desc()).limit(1))


def _case_context(db, analysis: Analysis) -> test_cases_graph.Context:
    """Build on what the earlier agents found, if they have run."""
    by_rules = analysis.engine == engines.RULES_ENGINE
    requirements: list[test_cases_graph.Listed] = []
    marked = select(TestCase).where(TestCase.project_id == analysis.project_id, TestCase.sample)
    samples = [
        Sample.model_validate(c, from_attributes=True) for c in db.scalars(marked.order_by(TestCase.number))
    ]
    style = Style(samples) if samples else None
    common: set[str] = set()
    if analysis.document_id:
        document = db.get_one(Document, analysis.document_id)
        title, text = document.title, document.text or ""
        reader = _reader(document, in_parts=not by_rules)
        found = _latest_report(db, Agent.requirements, document_id=document.id)
        if found:
            report = Report(**found)
        else:
            extraction = test_case_rules.extract(title, text) if by_rules else None
            report = extraction or Report(summary="", items=[])
        listed = [
            i
            for i in report.items
            if i.section in (RequirementSection.requirements, RequirementSection.rules)
        ]
        requirements = [
            test_cases_graph.Listed(id=i.id, text=i.detail or i.title, place=i.start or 0) for i in listed
        ]
        ready_made = None
        if by_rules:
            ready_made = adapt.write(report, style) if style else test_case_rules.from_requirements(report)
            added, common = more.write(report, title, text, style)
            ready_made += added
    else:
        design = db.get_one(Design, analysis.design_id)
        found = _latest_report(db, Agent.design_review, design_id=design.id)
        review = DesignReport(**found) if found else None
        if by_rules and review is None:
            raise PermanentError(
                "Review this design first. Without an AI model, the test cases come from its review."
            )
        ready_made = test_case_rules.from_design(review) if by_rules and review else None
        snapshot = Snapshot.model_validate_json(storage.get(f"{design.folder}{design.imports}/snapshot.json"))
        reader = Reader.whole(design.title, design_as_text(snapshot, review))
        if ready_made is None and not snapshot.has_layers and review is None:
            raise PermanentError(
                "Review this design first, so that the test cases can build on what is in the pictures."
            )
    same_source = (
        (TestCase.document_id == analysis.document_id)
        if analysis.document_id
        else (TestCase.design_id == analysis.design_id)
    )
    existing = db.scalars(
        select(TestCase.title).where(
            TestCase.project_id == analysis.project_id, same_source | TestCase.sample
        )
    )
    return test_cases_graph.Context(
        analysis_id=analysis.id,
        project_id=analysis.project_id,
        document_id=analysis.document_id,
        reader=reader,
        requirements=requirements,
        existing=list(existing),
        ready_made=ready_made,
        common=frozenset(common),
        style=style,
    )


def design_as_text(snapshot: Snapshot, review: DesignReport | None) -> str:
    purposes = {s.number: s.purpose for s in review.screens} if review else {}
    blocks = []
    for n, screen in enumerate(snapshot.screens, 1):
        lines = [f"Screen {n}: {screen.name}. {purposes.get(n, '')}".strip()]
        for x in screen.layers:
            if x.text:
                lines.append(f"- text: {' '.join(x.text.split())[:200]}")
            elif x.control:
                lines.append(f"- {'field' if x.field else 'control'}: {x.name[:80]}")
        blocks.append("\n".join(lines[:200]))
    if review and (tests := [i for i in review.items if i.section == "tests"]):
        blocks.append("Tests suggested in the design review:\n" + "\n".join(f"- {t.title}" for t in tests))
    return "\n\n".join(blocks)


def save_cases(db, analysis: Analysis, drafts: list[dict]) -> dict:
    """Add the new cases to the project, leaving out any whose title the same source already has."""
    db.execute(
        select(Project.id).where(Project.id == analysis.project_id).with_for_update()
    )  # for the numbers
    number = (
        db.scalar(select(func.max(TestCase.number)).where(TestCase.project_id == analysis.project_id)) or 0
    )
    subject = {"document_id": analysis.document_id, "design_id": analysis.design_id}
    taken = {
        title_key(t)
        for t in db.scalars(
            select(TestCase.title).where(
                TestCase.project_id == analysis.project_id,
                TestCase.sample
                | and_(
                    TestCase.document_id.is_not_distinct_from(analysis.document_id),
                    TestCase.design_id.is_not_distinct_from(analysis.design_id),
                ),
            )
        )
    }
    created = automated = 0
    for draft in drafts:
        if title_key(draft["title"]) in taken:
            continue
        taken.add(title_key(draft["title"]))
        created += 1
        automated += draft["script"] is not None
        values = draft | {"title": draft["title"][:300]}
        db.add(
            TestCase(
                project_id=analysis.project_id,
                number=number + created,
                engine=analysis.engine,
                **subject,
                **values,
            )
        )
    return {"created": created, "automated": automated, "known": len(drafts) - created}


# --- Failures ---------------------------------------------------------------------------------------------


@dramatiq.actor(time_limit=60 * 60_000, on_retry_exhausted="give_up", **_RETRY)
def investigate_failures(analysis_id: str) -> None:
    """Find out why tests of a run failed, report the defects among them, and look for duplicates."""
    with new_session() as db:
        analysis = _claim(db, Analysis, analysis_id)
        if analysis is None:
            return
        run = db.get_one(TestRun, analysis.run_id)
        folder, project_id = run.folder, run.project_id
        groups = evidence.group(_failures(db, run))
        known = bugs.known_bugs(db, project_id)
        new = [(s, f) for s, f in groups if s not in known]
        db.commit()  # don't hold a database connection while the model works

        def load_screenshot(failure: evidence.Failure) -> bytes | None:
            if "screenshot.png" not in failure.files:
                return None
            try:
                return storage.get(f"{folder}{failure.id}/screenshot.png")
            except storage.NotFound:
                return None

        context = failures_graph.Context(
            analysis_id=analysis.id,
            project_id=project_id,
            groups=new,
            load_screenshot=load_screenshot,
            refresh_issues=lambda: bugs.sync_issues(project_id),
            find_similar=lambda text: bugs.find_similar(project_id, text),
            use_model=analysis.engine != engines.RULES_ENGINE,
        )
        saved: list = []
        try:
            state = _run_graph(failures_graph.build_graph, context) if new else {"notes": []}
            problems = []
            if new:
                problems, saved = bugs.save(db, run, analysis.engine, new, state)
            for s, failures in groups:
                if bug := known.get(s):
                    db.refresh(bug, with_for_update=True)
                    problems.append(bugs.known_problem(bug, failures, bugs.seen_again(bug, run)))
            result = {"problems": problems, "notes": state["notes"]}
            values = {"status": JobStatus.ready, "result": result, "error": None}
        except PermanentError as exc:
            values = {"status": JobStatus.failed, "error": str(exc)}
        db.execute(update(Analysis).where(Analysis.id == analysis.id).values(**values, finished_at=now()))
        db.commit()
        bugs.index(db, saved)


_SCRIPT = TypeAdapter(Script)


def _failures(db, run: TestRun) -> list[evidence.Failure]:
    """Results that failed, were blocked, or passed only when they were tried again."""
    query = (
        select(TestResult, TestCase)
        .outerjoin(TestCase, TestCase.id == TestResult.test_case_id)
        .where(TestResult.run_id == run.id)
        .where(
            TestResult.outcome.in_([Outcome.failed, Outcome.blocked])
            | ((TestResult.outcome == Outcome.passed) & (TestResult.attempts > 1))
        )
        .order_by(TestResult.position)
    )
    found = []
    for r, case in db.execute(query):
        earlier = db.execute(
            select(TestRun.number, TestResult.outcome)
            .join(TestRun, TestRun.id == TestResult.run_id)
            .where(TestResult.test_case_id == r.test_case_id, TestRun.number < run.number)
            .where(TestResult.outcome.in_([Outcome.passed, Outcome.failed, Outcome.blocked]))
            .order_by(TestRun.number.desc())
            .limit(5)
        )
        found.append(
            evidence.Failure(
                id=str(r.id),
                number=r.number,
                title=r.title,
                category=r.category,
                outcome=r.outcome,
                message=r.message or "",
                script=_SCRIPT.validate_python(r.script),
                detail=r.detail,
                files=r.files,
                attempts=r.attempts,
                test_id=str(r.test_case_id or ""),
                priority=case.priority if case else "medium",
                expected=case.expected if case else "",
                history=[f"run {number}: {outcome}" for number, outcome in earlier] if r.test_case_id else [],
            )
        )
    return found


@dramatiq.actor(time_limit=10 * 60_000, max_retries=0)
def sync_tracker(project_id: str) -> None:
    try:
        bugs.sync_issues(uuid.UUID(project_id))
    except Exception:
        with new_session() as db:
            db.execute(
                update(Tracker)
                .where(Tracker.project_id == uuid.UUID(project_id))
                .values(status=JobStatus.failed, error="Copying the issues failed. Try again in a moment.")
            )
            db.commit()
        raise


# --- Changes ----------------------------------------------------------------------------------------------


@dramatiq.actor(time_limit=25 * 60_000, on_retry_exhausted="give_up", **_RETRY)
def plan_regression(analysis_id: str) -> None:
    """Work out what a change can break, and which tests to run for it."""
    with new_session() as db:
        analysis = _claim(db, Analysis, analysis_id)
        if analysis is None:
            return
        change = db.get_one(Change, analysis.change_id)
        try:
            context = regression_graph.Context(
                analysis_id=analysis.id,
                project_id=analysis.project_id,
                title=change.title,
                files=diff.parse(change.diff),
                tests=changes.candidates(db, analysis.project_id, change),
                use_model=analysis.engine != engines.RULES_ENGINE,
            )
            db.commit()  # don't hold a database connection while the model works
            state = _run_graph(regression_graph.build_graph, context)
            values = {"status": JobStatus.ready, "result": state["plan"], "error": None}
        except PermanentError as exc:
            values = {"status": JobStatus.failed, "error": str(exc)}
        db.execute(update(Analysis).where(Analysis.id == analysis.id).values(**values, finished_at=now()))
        db.commit()


# --- Performance, security and sign-off ---------------------------------------------------------------------


def _finish(db, analysis: Analysis, values: dict) -> None:
    """Unless someone stopped it in the meantime."""
    query = update(Analysis).where(Analysis.id == analysis.id, Analysis.status == JobStatus.running)
    db.execute(query.values(**values, finished_at=now()))
    db.commit()


@dramatiq.actor(time_limit=60 * 60_000, on_retry_exhausted="give_up", **_RETRY)
def test_performance(analysis_id: str) -> None:
    """Send the traffic of many users, and find what slows the application down."""
    with new_session() as db:
        analysis = _claim(db, Analysis, analysis_id)
        if analysis is None:
            return
        settings = db.get_one(Assessment, analysis.assessment_id).settings
        try:
            allowed = assessments.require_permission(db, analysis.project_id)  # it may have changed since
            query = select(TestCase).where(TestCase.project_id == analysis.project_id)
            cases = db.scalars(query.where(TestCase.id.in_([uuid.UUID(i) for i in settings["tests"]])))
            gates = assessments.gates_of(db, analysis.project_id)
            context = performance_graph.Context(
                analysis_id=analysis.id,
                project_id=analysis.project_id,
                kind=settings["kind"],
                users=min(settings["users"], allowed.max_users),
                seconds=settings["seconds"],
                most_users=min(settings["most_users"], allowed.max_users),
                pause_ms=settings["pause_ms"],
                tests=[
                    (c.number, c.title, ApiScript(**c.script))
                    for c in sorted(cases, key=lambda c: c.number)
                    if c.script and c.script["type"] == "api"
                ],
                pages=settings["pages"],
                target=assessments.target_of(db, analysis.project_id),
                metrics_url=allowed.metrics_url,
                limits=Limits(p95_ms=gates.p95_ms, error_rate=gates.error_rate),
                use_model=analysis.engine != engines.RULES_ENGINE,
                progress=assessments.progress_of(analysis.id),
            )
            db.commit()  # don't hold a database connection while the test runs
            result = _run_graph(performance_graph.build_graph, context)["report"]
            values = {"status": JobStatus.ready, "result": result, "error": None}
        except PermanentError as exc:
            values = {"status": JobStatus.failed, "error": str(exc)}
        _finish(db, analysis, values)


@dramatiq.actor(time_limit=40 * 60_000, on_retry_exhausted="give_up", **_RETRY)
def scan_security(analysis_id: str) -> None:
    """Look for weaknesses in the code, its packages and the running application."""
    with new_session() as db:
        analysis = _claim(db, Analysis, analysis_id)
        if analysis is None:
            return
        assessment = db.get_one(Assessment, analysis.assessment_id)
        settings, project_id = assessment.settings, analysis.project_id
        try:
            files, notes, partial = [], [], False
            if settings["code"]:
                files, notes = source.from_zip(storage.get(assessment.folder + assessments.ARCHIVE))
            elif settings["change_id"]:
                change = db.get(Change, uuid.UUID(settings["change_id"]))
                if change is None:
                    raise PermanentError("This change no longer exists.")
                files, partial = source.from_diff(change.diff), True
                notes = [f"Only the lines that change {change.number} adds were read, not all of the code."]
            if settings["probe"]:
                assessments.require_permission(db, project_id)
            context = security_graph.Context(
                analysis_id=analysis.id,
                project_id=project_id,
                files=files,
                partial=partial,
                look_up=settings["lookup_packages"],
                probe=settings["probe"],
                include_changes=settings["include_changes"],
                target=assessments.target_of(db, project_id),
                operations=assessments.operations_of(db, project_id) if settings["probe"] else [],
                notes=notes,
                use_model=analysis.engine != engines.RULES_ENGINE,
                progress=assessments.progress_of(analysis.id),
            )
            db.commit()  # don't hold a database connection during the scan
            result = _run_graph(security_graph.build_graph, context)["report"]
            values = {"status": JobStatus.ready, "result": result, "error": None}
        except storage.NotFound:
            values = {"status": JobStatus.failed, "error": "The code is no longer there. Upload it again."}
        except PermanentError as exc:
            values = {"status": JobStatus.failed, "error": str(exc)}
        _finish(db, analysis, values)
        assessments.forget_code(assessment)


_WAIT = 3_000  # milliseconds between two looks at what the other agents are doing
_PATIENCE = 3 * 60 * 60  # seconds


@dramatiq.actor(time_limit=10 * 60_000, on_retry_exhausted="give_up", **_RETRY)
def sign_off(analysis_id: str) -> None:
    """Have the other agents bring the evidence up to date, one after the other, and then judge it.

    It doesn't keep a worker thread while it waits. It looks, and queues itself again.
    """
    with new_session() as db:
        analysis = _claim(db, Analysis, analysis_id)
        if analysis is None:
            return
        try:
            if _still_collecting(db, analysis):
                sign_off.send_with_options(args=(analysis_id,), delay=_WAIT)
                return
            assessment = db.get_one(Assessment, analysis.assessment_id)
            context = sign_off_graph.Context(
                analysis_id=analysis.id,
                project_id=analysis.project_id,
                gates=assessments.gates_of(db, analysis.project_id),
            )
            notes = assessment.settings.get("notes", [])
            db.commit()
            result = _run_graph(sign_off_graph.build_graph, context)["report"] | {"notes": notes}
            values = {"status": JobStatus.ready, "result": result, "error": None}
        except PermanentError as exc:
            values = {"status": JobStatus.failed, "error": str(exc)}
        _finish(db, analysis, values)


def _still_collecting(db, analysis: Analysis) -> bool:
    """Start the next agent if the one before is done. In a fixed order, so that a load test disturbs nothing."""
    # Locked until the commit, so that a message that arrives twice can't start an agent twice.
    assessment = db.get_one(Assessment, analysis.assessment_id, with_for_update=True, populate_existing=True)
    settings = dict(assessment.settings)
    children, notes = dict(settings.get("children", {})), list(settings.get("notes", []))
    done = list(settings.get("done", []))
    late = (now() - assessment.created_at).total_seconds() > _PATIENCE
    waiting, starting = False, None
    for name in settings["run_first"]:
        if name in done:
            continue
        if late:
            notes.append(
                f"The {_CHILDREN[name]} did not finish within three hours. Its evidence is left out."
            )
        elif name not in children:
            try:
                child = _start_child(db, assessment, name)
            except PermanentError as exc:
                notes.append(f"The {_CHILDREN[name]} could not start. {exc}")
                done.append(name)
                continue
            waiting = True
            if child:
                children[name] = str(child.id)
                detail = {"number": child.number}
                db.add(
                    AgentStep(
                        analysis_id=analysis.id, name=f"run_{name}", status=JobStatus.running, detail=detail
                    )
                )
                starting = (test_performance if name == "performance" else scan_security, child.analysis.id)
            break
        else:
            state, note = _state_of_child(db, name, children[name])
            if state is None:
                _child_step(db, analysis, name)
                waiting = True
                break
            _child_step(db, analysis, name, state)
            if note:
                notes.append(note)
        done.append(name)
    assessment.settings = settings | {"children": children, "notes": notes, "done": done}
    db.commit()
    if starting:
        actor, child_id = starting
        actor.send(str(child_id))
    return waiting


_CHILDREN = {"tests": "test run", "security": "security scan", "performance": "load test"}


def _child_step(db, analysis: Analysis, name: str, state: JobStatus | None = None) -> None:
    """Show on the sign-off that another agent works for it. The API starts the test run, so its step begins here."""
    query = select(AgentStep).where(AgentStep.analysis_id == analysis.id, AgentStep.name == f"run_{name}")
    step = db.scalar(query)
    if step is None:
        step = AgentStep(analysis_id=analysis.id, name=f"run_{name}", status=JobStatus.running, detail={})
        db.add(step)
    if state:
        step.status, step.finished_at = state, now()


def _state_of_child(db, name: str, child_id: str) -> tuple[JobStatus | None, str]:
    """None while it works. Then how it ended, with a note if it did not go well."""
    model = TestRun if name == "tests" else Assessment
    child = db.get(model, uuid.UUID(child_id), populate_existing=True)
    if child is None:
        return JobStatus.failed, f"The {_CHILDREN[name]} was deleted."
    if name == "tests":
        if child.status in (RunStatus.queued, RunStatus.running):
            return None, ""
        good, error = child.status == RunStatus.done, child.error or "It was stopped."
    else:
        db.refresh(child.analysis)
        if child.analysis.status in assessments.ACTIVE:
            return None, ""
        good, error = child.analysis.status == JobStatus.ready, child.analysis.error or ""
    if good:
        return JobStatus.ready, ""
    return JobStatus.failed, f"The {_CHILDREN[name]} did not finish. {error}"


def _start_child(db, assessment: Assessment, name: str) -> Assessment | None:
    """None: something else has to finish first."""
    project_id, user_id = assessment.project_id, assessment.created_by
    if name == "tests":
        raise PermanentError("See the other notes.")  # the API starts it, or says why it can't
    if name == "security":
        if assessments.scan_active(db, project_id):
            return None
        change = db.scalar(
            select(Change.id).where(Change.project_id == project_id).order_by(Change.number.desc()).limit(1)
        )
        settings = {
            "probe": assessments.permission(db, project_id) is not None,
            "code": False,
            "change_id": str(change) if change else None,
            "lookup_packages": False,
            "include_changes": False,
        }
        if not settings["probe"] and not change:
            assessments.require_permission(db, project_id)
        return assessments.add_security_scan(db, project_id, settings, user_id)
    if assessments.load_test_active(db) or assessments.run_active(db, project_id):
        return None
    allowed = assessments.require_permission(db, project_id)
    last = db.scalar(
        select(Assessment.settings)
        .where(Assessment.project_id == project_id, Assessment.agent == Agent.performance)
        .where(Assessment.settings["kind"].astext == "load")
        .order_by(Assessment.number.desc())
        .limit(1)
    )
    settings = last or {
        "kind": "load", "users": min(10, allowed.max_users), "seconds": 60, "pause_ms": 500, "tests": [],
        "pages": ["/"] if allowed.app_url else [],
    }  # fmt: skip
    users = min(settings["users"], allowed.max_users)
    return assessments.add_performance_test(
        db, project_id, settings | {"users": users, "most_users": users}, user_id
    )


def _checkpoints():
    return PostgresSaver.from_conn_string(
        get_settings().database_url.replace("postgresql+psycopg://", "postgresql://")
    )


class _Paused(Exception):
    """The agent has worked for long enough for one job. Another job continues after its last finished step."""


def _run_graph(build_graph, context, pause_after: int | None = None) -> dict:
    """Run an agent. `pause_after` is in milliseconds, for agents whose work grows with the length of a document."""
    thread = str(context.analysis_id)
    started = time.monotonic()
    with new_session() as db:
        analysis = db.get_one(Analysis, context.analysis_id)
        lessons = learning.lessons(db, analysis.project_id, Agent(analysis.agent))
    # The limit is there to stop endless loops. A step per part of a long document is not one.
    config = {"configurable": {"thread_id": thread}, "recursion_limit": 10_000}
    with _checkpoints() as saver:
        graph = build_graph(saver)
        resuming = saver.get_tuple(config) is not None
        if resuming:
            with new_session() as db:  # keep the log to one line per finished step
                db.execute(
                    delete(AgentStep).where(
                        AgentStep.analysis_id == context.analysis_id, AgentStep.status != JobStatus.ready
                    )
                )
                db.commit()
        try:
            with learning.using(lessons):
                steps = graph.stream(
                    None if resuming else {}, config, context=context, durability="sync", stream_mode="values"
                )
                for number, _ in enumerate(steps):
                    # The first is the state from before, so every job finishes at least one step.
                    if pause_after and number and (time.monotonic() - started) * 1000 > pause_after:
                        steps.close()
                        break
        except PermanentError:
            saver.delete_thread(thread)
            raise
        state = graph.get_state(config)
        if state.next:
            raise _Paused
        saver.delete_thread(thread)
        return state.values
