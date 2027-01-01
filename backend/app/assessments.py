"""Performance tests, security scans and sign-offs: starting them, stopping them, and who may be tested.

Used by the API and by the worker, so this module doesn't import the runner.
"""

import time
import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app import storage
from app.agents.design.snapshot import Snapshot
from app.agents.performance.rules import NAMES as KINDS
from app.agents.requirements.engines import RULES_ENGINE, current_name
from app.agents.sign_off.evidence import stored_gates
from app.agents.sign_off.schema import Gates
from app.db import new_session
from app.errors import PermanentError
from app.models import (
    ActiveTesting,
    Agent,
    AgentStep,
    Analysis,
    Assessment,
    Change,
    Design,
    Document,
    DocumentKind,
    JobStatus,
    Project,
    QualityGates,
    RunStatus,
    TestCase,
    TestEnvironment,
    TestRun,
    now,
)
from app.security import read_variables
from app.testing import execute, openapi, runs

ACTIVE = [JobStatus.queued, JobStatus.running]
STOPPED = "Someone stopped this before the end."
NAMES = {
    Agent.performance: "Performance test",
    Agent.security: "Security scan",
    Agent.sign_off: "Sign-off",
    Agent.visual: "Visual comparison",
}
ARCHIVE = "code.zip"
_ONE_LOAD_TEST = 7_026_100  # any number that is not used for another lock


def gates_of(db: Session, project_id: uuid.UUID) -> Gates:
    return stored_gates(db.get(QualityGates, project_id))


# --- Permission -------------------------------------------------------------------------------------------


def permission(db: Session, project_id: uuid.UUID) -> ActiveTesting | None:
    """The owner's permission, if it is still about the addresses that tests use today."""
    found = db.get(ActiveTesting, project_id)
    environment = db.get(TestEnvironment, project_id)
    if found is None or environment is None:
        return None
    same = (found.app_url, found.api_url) == (environment.app_url, environment.api_url)
    return found if same else None


def require_permission(db: Session, project_id: uuid.UUID) -> ActiveTesting:
    found = permission(db, project_id)
    if found is None:
        raise PermanentError(
            "An owner has to allow load tests and security checks for the project's addresses first, under Settings."
        )
    return found


def target_of(db: Session, project_id: uuid.UUID) -> execute.Target:
    found = db.get(TestEnvironment, project_id)
    if found is None:
        return execute.Target(None, None, {})
    return execute.Target(found.app_url, found.api_url, read_variables(found.variables))


def operations_of(db: Session, project_id: uuid.UUID) -> list[openapi.Operation]:
    """The requests in the project's API descriptions."""
    query = select(Document.text).where(
        Document.project_id == project_id,
        Document.kind == DocumentKind.api_spec,
        Document.status == JobStatus.ready,
    )
    found: dict[str, openapi.Operation] = {}
    for described in db.scalars(query.order_by(Document.created_at.desc())):
        try:
            for operation in openapi.read(described or "").operations:
                found.setdefault(operation.name, operation)
        except PermanentError:
            continue
    return list(found.values())


# --- Starting ---------------------------------------------------------------------------------------------


def _create(
    db: Session, project_id: uuid.UUID, agent: Agent, title: str, settings: dict[str, Any],
    user_id: uuid.UUID | None,
) -> Assessment:  # fmt: skip
    db.execute(select(Project.id).where(Project.id == project_id).with_for_update())  # for the number
    mine = (Assessment.project_id == project_id, Assessment.agent == agent)
    busy = select(Analysis.id).join(Assessment, Analysis.assessment_id == Assessment.id)
    if db.scalar(busy.where(*mine, Analysis.status.in_(ACTIVE)).limit(1)):
        raise PermanentError(
            f"A {NAMES[agent].lower()} is already running in this project. Wait until it is done."
        )
    row = Assessment(
        id=uuid.uuid4(),
        project_id=project_id,
        agent=agent,
        number=(db.scalar(select(func.max(Assessment.number)).where(*mine)) or 0) + 1,
        title=title,
        settings=settings,
        created_by=user_id,
    )
    row.analysis = Analysis(
        project_id=project_id,
        agent=agent,
        engine=RULES_ENGINE if agent == Agent.visual else current_name(),  # it only measures
        status=JobStatus.queued,
        created_by=user_id,
    )
    db.add(row)
    db.flush()
    return row


def load_test_active(db: Session) -> bool:
    query = select(Analysis.id).where(Analysis.agent == Agent.performance, Analysis.status.in_(ACTIVE))
    return db.scalar(query.limit(1)) is not None


def scan_active(db: Session, project_id: uuid.UUID) -> bool:
    query = select(Analysis.id).where(Analysis.agent == Agent.security, Analysis.status.in_(ACTIVE))
    return db.scalar(query.where(Analysis.project_id == project_id).limit(1)) is not None


def run_active(db: Session, project_id: uuid.UUID) -> bool:
    active = [RunStatus.queued, RunStatus.running]
    query = select(TestRun.id).where(TestRun.project_id == project_id, TestRun.status.in_(active))
    return db.scalar(query.limit(1)) is not None


def default_tests(db: Session, project_id: uuid.UUID) -> list[uuid.UUID]:
    """API tests that only read. Those of the category performance and functional are what people do most."""
    query = (
        select(TestCase.id, TestCase.category)
        .where(TestCase.project_id == project_id, TestCase.script["type"].astext == "api")
        .where(TestCase.changes_data.is_(False))
        .order_by(TestCase.number)
    )
    found = db.execute(query).all()
    usual = [r.id for r in found if r.category in ("functional", "performance")]
    return (usual or [r.id for r in found])[:40]


def add_performance_test(
    db: Session, project_id: uuid.UUID, settings: dict[str, Any], user_id: uuid.UUID | None
) -> Assessment:
    """The caller commits and queues it."""
    allowed = require_permission(db, project_id)
    if max(settings["users"], settings["most_users"]) > allowed.max_users:
        raise PermanentError(f"The owner allowed at most {allowed.max_users} users at once.")
    # Two load tests at the same time would measure each other, also those of different projects.
    db.execute(text("select pg_advisory_xact_lock(:n)"), {"n": _ONE_LOAD_TEST})
    if load_test_active(db):
        raise PermanentError("Another load test is running on this server. Wait until it is done.")
    if run_active(db, project_id):
        raise PermanentError("A test run is under way, and the load would disturb it. Wait until it is done.")
    if not settings["tests"]:
        settings = settings | {"tests": [str(i) for i in default_tests(db, project_id)]}
    if not settings["tests"] and not settings["pages"]:
        raise PermanentError(
            "There is no API test that only reads. Choose tests, or give the path of a page."
        )
    title = f"{KINDS[settings['kind']]} with {settings['users']} user{'' if settings['users'] == 1 else 's'}"
    return _create(db, project_id, Agent.performance, title, settings, user_id)


def add_security_scan(
    db: Session, project_id: uuid.UUID, settings: dict[str, Any], user_id: uuid.UUID | None
) -> Assessment:
    """`settings` says what to look at: probe, code, change_id. The caller stores the code, commits and queues it."""
    looks = []
    if settings["code"]:
        looks.append("code")
    if settings["change_id"]:
        change = db.get(Change, uuid.UUID(settings["change_id"]))
        if change is None or change.project_id != project_id:
            raise PermanentError("This change no longer exists.")
        looks.append(f"change {change.number}")
    if settings["probe"]:
        require_permission(db, project_id)
        looks.append("running application")
    if not looks:
        raise PermanentError("Choose what to scan: the running application, the code or a change.")
    title = " and ".join(looks)
    return _create(db, project_id, Agent.security, title[0].upper() + title[1:], settings, user_id)


def add_sign_off(
    db: Session, project_id: uuid.UUID, title: str, settings: dict[str, Any], user_id: uuid.UUID | None
) -> Assessment:
    return _create(db, project_id, Agent.sign_off, title, settings, user_id)


def add_run_for_sign_off(
    db: Session, project_id: uuid.UUID, include_changes: bool, user_id: uuid.UUID | None
) -> tuple[TestRun, list[str]]:
    """Every test that can run by itself. Says what had to be left out."""
    target = target_of(db, project_id)
    usable = [t for t, url in (("api", target.api_url), ("browser", target.app_url)) if url]
    query = select(TestCase.id, TestCase.script["type"].astext.label("type"), TestCase.changes_data).where(
        TestCase.project_id == project_id, TestCase.script["type"].astext.in_(["api", "browser"])
    )
    cases = db.execute(query.order_by(TestCase.number)).all()
    ids = [c.id for c in cases if c.type in usable and (include_changes or not c.changes_data)]
    notes = []
    if away := sum(c.type not in usable for c in cases):
        notes.append(f"{away} tests were not run, because the project has no address for them.")
    if skipped := sum(c.type in usable and c.changes_data and not include_changes for c in cases):
        notes.append(f"{skipped} tests that change data were not run.")
    run = runs.create(db, project_id, ids, include_changes, retries=1, parallel=2, user_id=user_id)
    return run, notes


def add_visual_comparison(
    db: Session, project_id: uuid.UUID, settings: dict[str, Any], user_id: uuid.UUID | None
) -> Assessment:
    """`settings`: design_id, screens (their numbers), path, steps and check_words. The caller commits and queues it."""
    design = db.get(Design, uuid.UUID(settings["design_id"]))
    if design is None or design.project_id != project_id:
        raise PermanentError("This design no longer exists.")
    if not design.imports:
        raise PermanentError("This design is not imported yet. Wait until it is ready.")
    environment = db.get(TestEnvironment, project_id)
    if environment is None or not environment.app_url:
        raise PermanentError(
            "Set the address of the application first, on the Test runs page under “Where tests run”."
        )
    snapshot = Snapshot.model_validate_json(storage.get(f"{design.folder}{design.imports}/snapshot.json"))
    for number in settings["screens"]:
        if number > len(snapshot.screens):
            raise PermanentError("This design has fewer screens now. Choose them again.")
        screen = snapshot.screens[number - 1]
        if not screen.layers:
            raise PermanentError(
                "This design was added as pictures, which don't say how large or which colour things are. "
                "Import it from Figma, or upload its Figma JSON."
            )
        if not 240 <= screen.width <= 3840:
            raise PermanentError(
                f"“{screen.name}” is {screen.width:g} px wide. Choose screens from 240 to 3840 px."
            )
    settings = settings | {"import": design.imports, "design": design.title}
    return _create(
        db, project_id, Agent.visual, f"{design.title} and {settings['path']}"[:300], settings, user_id
    )


# --- Stopping and removing --------------------------------------------------------------------------------


class Stopped(PermanentError):
    """Someone stopped it while the agent was working."""


def stop(db: Session, row: Assessment) -> None:
    """The worker notices within seconds. The caller commits."""
    db.refresh(row.analysis, with_for_update=True)
    if row.analysis.status not in ACTIVE:
        return
    row.analysis.status, row.analysis.error, row.analysis.finished_at = JobStatus.failed, STOPPED, now()
    db.execute(
        update(AgentStep)
        .where(AgentStep.analysis_id == row.analysis.id, AgentStep.status == JobStatus.running)
        .values(status=JobStatus.failed, finished_at=now())
    )
    children = row.settings.get("children", {})
    if run_id := children.get("tests"):
        run = db.get(TestRun, uuid.UUID(run_id), with_for_update=True)
        if run and run.status in (RunStatus.queued, RunStatus.running):
            runs.cancel(run)
    for name in ("security", "performance"):
        if (i := children.get(name)) and (child := db.get(Assessment, uuid.UUID(i))):
            stop(db, child)


def forget_code(row: Assessment) -> None:
    """Code is only kept until it was scanned."""
    if row.agent == Agent.security and row.settings.get("code"):
        storage.delete(row.folder + ARCHIVE)


def progress_of(analysis_id: uuid.UUID) -> Callable[[dict[str, Any]], None]:
    """For agents that work for minutes: shows how far they are, and stops them when someone asked for that."""
    last = 0.0

    def report(detail: dict[str, Any]) -> None:
        nonlocal last
        if time.monotonic() - last < 2:
            return
        last = time.monotonic()
        with new_session() as db:
            status = db.scalar(select(Analysis.status).where(Analysis.id == analysis_id))
            if status != JobStatus.running:  # also when it was deleted
                raise Stopped(STOPPED)
            db.execute(
                update(AgentStep)
                .where(AgentStep.analysis_id == analysis_id, AgentStep.status == JobStatus.running)
                .values(detail=detail)
            )
            db.commit()

    return report
