"""Performance tests, security scans, visual comparisons, and the sign-off of a release."""

import uuid
from collections.abc import Callable
from contextlib import suppress
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

import dramatiq
from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from pydantic import AfterValidator, BaseModel, Field, StringConstraints, field_validator
from sqlalchemy import select

from app import assessment_report, assessments, bugs, storage
from app.agents.findings import Finding
from app.agents.performance.schema import Kind
from app.agents.security.probe import SECOND_USER
from app.agents.sign_off.schema import Gates
from app.config import get_settings
from app.errors import PermanentError
from app.models import (
    ActiveTesting,
    Agent,
    Analysis,
    Assessment,
    Bug,
    JobStatus,
    QualityGates,
    TestCase,
    TestEnvironment,
    User,
    now,
)
from app.routers.jobs import enqueue
from app.runner import compare_visually, run_tests
from app.schemas import AssessmentOut, AssessmentSummary, BugSummary, PermissionOut, StepOut
from app.security import Access, Db, Editor, Owner, Viewer, read_variables
from app.tasks import scan_security, sign_off, test_performance
from app.testing.script import parse_line

router = APIRouter(prefix="/projects/{project_id}", tags=["assessments"])
_IN_LIST = ("summary", "verdict", "counts", "parts", "capacity")


def _path(value: str) -> str:
    if not value.startswith("/") or value.startswith("//") or "\\" in value:
        raise ValueError("Give the path of a page, such as /login")
    return value


def _metrics(value: str) -> str:
    value = value.strip()
    parts = urlsplit(value)
    if value and (parts.scheme not in {"http", "https"} or not parts.hostname or parts.username):
        raise ValueError("Give an address such as http://localhost:8000/metrics")
    return value


# --- Permission and quality gates -------------------------------------------------------------------------


class PermissionIn(BaseModel):
    confirmed: Literal[True] = Field(
        description="These addresses are a test system that we may put under load."
    )
    max_users: int = Field(20, ge=1, le=500)
    metrics_url: Annotated[str, StringConstraints(max_length=500), AfterValidator(_metrics)] = ""


def _permission(db: Db, access: Access) -> PermissionOut:
    environment = db.get(TestEnvironment, access.project.id)
    row = assessments.permission(db, access.project.id)
    name = db.scalar(select(User.name).where(User.id == row.allowed_by)) if row else None
    return PermissionOut(
        allowed=row is not None,
        app_url=environment.app_url if environment else None,
        api_url=environment.api_url if environment else None,
        max_users=row.max_users if row else 20,
        metrics_url=row.metrics_url if row else None,
        allowed_by=name,
        allowed_at=row.allowed_at if row else None,
        other_token=SECOND_USER in read_variables(environment.variables if environment else None),
    )


@router.get("/testing-permission")
def get_permission(access: Viewer, db: Db) -> PermissionOut:
    return _permission(db, access)


@router.put("/testing-permission")
def give_permission(body: PermissionIn, access: Owner, db: Db) -> PermissionOut:
    """For the addresses that tests use now. It ends when someone changes them."""
    environment = db.get(TestEnvironment, access.project.id)
    if environment is None or not (environment.app_url or environment.api_url):
        raise HTTPException(409, "Set the addresses first, on the Test runs page under “Where tests run”.")
    db.merge(
        ActiveTesting(
            project_id=access.project.id,
            app_url=environment.app_url,
            api_url=environment.api_url,
            max_users=body.max_users,
            metrics_url=body.metrics_url or None,
            allowed_by=access.user.id,
            allowed_at=now(),
        )
    )
    where = ", ".join(filter(None, (environment.app_url, environment.api_url)))
    access.audit(db, "active_testing.allowed", f"{where}, up to {body.max_users} users")
    db.commit()
    return _permission(db, access)


@router.delete("/testing-permission", status_code=204)
def end_permission(access: Owner, db: Db) -> None:
    """What runs at the moment is stopped too."""
    row = db.get(ActiveTesting, access.project.id)
    if row is None:
        return
    db.delete(row)
    for running in _running(db, access.project.id, (Agent.performance, Agent.security)):
        if running.agent == Agent.performance or running.settings["probe"]:
            assessments.stop(db, running)
    access.audit(db, "active_testing.ended", access.project.name)
    db.commit()


def _running(db: Db, project_id: uuid.UUID, agents: tuple[Agent, ...]) -> list[Assessment]:
    query = select(Assessment).join(Analysis, Analysis.assessment_id == Assessment.id)
    query = query.where(Assessment.project_id == project_id, Assessment.agent.in_(agents))
    return list(db.scalars(query.where(Analysis.status.in_(assessments.ACTIVE))))


@router.get("/quality-gates")
def get_gates(access: Viewer, db: Db) -> Gates:
    return assessments.gates_of(db, access.project.id)


@router.put("/quality-gates")
def set_gates(body: Gates, access: Owner, db: Db) -> Gates:
    body.required = list(dict.fromkeys(body.required))
    db.merge(QualityGates(project_id=access.project.id, gates=body.model_dump()))
    access.audit(db, "quality_gates.changed", f"{len(body.required)} areas are required")
    db.commit()
    return body


# --- Starting ---------------------------------------------------------------------------------------------


class PerformanceIn(BaseModel):
    kind: Kind = "load"
    users: int = Field(10, ge=1, le=500, description="How many people use the application at the same time.")
    seconds: int = Field(60, ge=10, le=1800)
    most_users: int = Field(0, ge=0, le=500, description="Only for a stress test. 0: four times as many.")
    pause_ms: int = Field(
        500, ge=0, le=60_000, description="How long a person waits before the next request."
    )
    tests: list[uuid.UUID] = Field([], max_length=40, description="API tests. Empty: those that only read.")
    pages: list[Annotated[str, StringConstraints(max_length=500), AfterValidator(_path)]] = Field(
        [], max_length=20
    )
    include_changes: bool = Field(False, description="Allow tests that create, change or delete data.")


@router.post("/performance-tests", status_code=202)
def start_performance_test(body: PerformanceIn, access: Editor, db: Db) -> AssessmentOut:
    query = select(TestCase).where(TestCase.project_id == access.project.id, TestCase.id.in_(body.tests))
    chosen = db.scalars(query).all() if body.tests else []
    if any(not c.script or c.script["type"] != "api" for c in chosen) or len(chosen) != len(set(body.tests)):
        raise HTTPException(422, "Choose API tests of this project.")
    if not body.include_changes and any(c.changes_data for c in chosen):
        raise HTTPException(422, "Some of these tests change data. Allow that, or leave them out.")
    most = max(body.users, body.most_users or 0)
    if body.kind == "stress" and not body.most_users:
        allowed = assessments.permission(db, access.project.id)
        most = max(body.users, min(4 * body.users, allowed.max_users)) if allowed else 4 * body.users
    settings = body.model_dump(mode="json", exclude={"include_changes"}) | {
        "most_users": most if body.kind == "stress" else body.users
    }
    return _start(
        access, db, lambda: assessments.add_performance_test(db, access.project.id, settings, access.user.id),
        test_performance,
    )  # fmt: skip


@router.post("/security-scans", status_code=202)
def start_security_scan(
    access: Editor,
    db: Db,
    probe: Annotated[bool, Form(description="Send requests to the running application.")] = False,
    lookup_packages: Annotated[
        bool,
        Form(
            description="Send names and versions of the packages to osv.dev, to find known vulnerabilities."
        ),
    ] = False,
    include_changes: Annotated[bool, Form(description="Also try requests that change data.")] = False,
    change_id: Annotated[uuid.UUID | None, Form()] = None,
    file: Annotated[UploadFile | None, File(description="A ZIP file of the code.")] = None,
) -> AssessmentOut:
    limit, data = get_settings().max_upload_mb, None
    if file is not None:
        data = file.file.read(limit * 1024 * 1024 + 1)
        if len(data) > limit * 1024 * 1024:
            raise HTTPException(413, f"This file is larger than {limit} MB. Leave out libraries and data.")
        if not data.startswith(b"PK"):
            raise HTTPException(415, "Upload the code as a ZIP file.")
    if data and change_id:
        raise HTTPException(422, "Scan either all of the code or a change.")
    settings = {
        "probe": probe,
        "code": data is not None,
        "change_id": str(change_id) if change_id else None,
        "lookup_packages": lookup_packages,
        "include_changes": include_changes,
    }

    def add() -> Assessment:
        row = assessments.add_security_scan(db, access.project.id, settings, access.user.id)
        if data:
            storage.put(row.folder + assessments.ARCHIVE, data)
        return row

    return _start(access, db, add, scan_security)


class SignOffIn(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    run_first: list[Literal["tests", "security", "performance"]] = Field(
        [], description="What to do again before judging, so that the evidence is new."
    )
    include_changes: bool = Field(False, description="Also run tests that create, change or delete data.")


@router.post("/sign-offs", status_code=202)
def start_sign_off(body: SignOffIn, access: Editor, db: Db) -> AssessmentOut:
    order = [n for n in ("tests", "security", "performance") if n in body.run_first]
    settings: dict[str, Any] = {"run_first": order, "children": {}, "notes": [], "done": []}
    run = None

    def add() -> Assessment:
        nonlocal run
        row = assessments.add_sign_off(db, access.project.id, body.title, settings, access.user.id)
        if "tests" in order:
            try:
                run, notes = assessments.add_run_for_sign_off(
                    db, access.project.id, body.include_changes, access.user.id
                )
                db.flush()
                row.settings = settings | {"children": {"tests": str(run.id)}, "notes": notes}
            except PermanentError as exc:
                note = f"The test run could not start. {exc}"
                row.settings = settings | {"done": ["tests"], "notes": [note]}
        return row

    out = _start(access, db, add, sign_off)
    if run:
        with suppress(HTTPException):  # the sign-off sees that the run failed, and says so
            enqueue(db, run, run_tests)
    return out


class VisualIn(BaseModel):
    design_id: uuid.UUID
    screens: list[Annotated[int, Field(ge=1)]] = Field(
        min_length=1, max_length=4, description="Numbers of screens. The page is opened at the size of each."
    )
    path: Annotated[str, StringConstraints(max_length=500), AfterValidator(_path)]
    steps: list[Annotated[str, StringConstraints(max_length=1000)]] = Field(
        [],
        max_length=50,
        description="How to get from the page to the screen, in the language of browser tests.",
    )
    check_words: bool = Field(True, description="Turn off when the page shows other data than the design.")

    @field_validator("screens")
    @classmethod
    def _once(cls, screens: list[int]) -> list[int]:
        return list(dict.fromkeys(screens))

    @field_validator("steps")
    @classmethod
    def _valid(cls, lines: list[str]) -> list[str]:
        steps = [parse_line(x) for x in lines if x.strip()]
        if any(s.action == "size" for s in steps):
            raise ValueError("Leave out “size”. The design decides it.")
        return [s.line() for s in steps]


@router.post("/visual-comparisons", status_code=202)
def start_visual_comparison(body: VisualIn, access: Editor, db: Db) -> AssessmentOut:
    """Compare a page of the running application with screens of a design."""
    settings = body.model_dump(mode="json")
    return _start(
        access, db, lambda: assessments.add_visual_comparison(db, access.project.id, settings, access.user.id),
        compare_visually,
    )  # fmt: skip


def _start(access: Access, db: Db, add: Callable[[], Assessment], actor: dramatiq.Actor) -> AssessmentOut:
    try:
        row = add()
    except PermanentError as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from None
    access.audit(db, f"{row.agent}.started", f"{row.number}: {row.title}")
    db.commit()
    enqueue(db, row.analysis, actor)
    return _out(db, row)


# --- Reading ----------------------------------------------------------------------------------------------


def _find(db: Db, access: Access, assessment_id: uuid.UUID) -> Assessment:
    row = db.get(Assessment, assessment_id)
    if row is None or row.project_id != access.project.id:
        raise HTTPException(404, "This was not found. It may have been deleted.")
    return row


def _fields(row: Assessment, analysis: Any, name: str | None) -> dict[str, Any]:
    return {k: getattr(row, k) for k in ("id", "agent", "number", "title", "created_at", "decision")} | {
        "created_by": name,
        **{k: getattr(analysis, k) for k in ("status", "error", "finished_at", "engine")},
    }


def _out(db: Db, row: Assessment) -> AssessmentOut:
    name = db.scalar(select(User.name).where(User.id == row.created_by))
    result = row.analysis.result
    return AssessmentOut(
        **_fields(row, row.analysis, name),
        **{k: (result or {}).get(k) for k in _IN_LIST},
        settings=row.settings,
        result=result,
        steps=[StepOut.model_validate(s) for s in row.analysis.steps],
    )


@router.get("/assessments")
def list_assessments(
    access: Viewer, db: Db, agent: Literal["performance", "security", "sign_off", "visual"]
) -> list[AssessmentSummary]:
    query = (
        select(
            Assessment,
            User.name,
            Analysis.status,
            Analysis.error,
            Analysis.finished_at,
            Analysis.engine,
            *(Analysis.result[k].label(f"r_{k}") for k in _IN_LIST),  # the whole result can be large
        )
        .join(Analysis, Analysis.assessment_id == Assessment.id)
        .outerjoin(User, User.id == Assessment.created_by)
        .where(Assessment.project_id == access.project.id, Assessment.agent == agent)
        .order_by(Assessment.number.desc())
        .limit(100)
    )
    return [
        AssessmentSummary(**_fields(r.Assessment, r, r.name), **{k: getattr(r, f"r_{k}") for k in _IN_LIST})
        for r in db.execute(query)
    ]


@router.get("/assessments/{assessment_id}")
def get_assessment(assessment_id: uuid.UUID, access: Viewer, db: Db) -> AssessmentOut:
    return _out(db, _find(db, access, assessment_id))


@router.get("/assessments/{assessment_id}/report.html")
def get_report(assessment_id: uuid.UUID, access: Viewer, db: Db) -> Response:
    """The report as one file, to send to someone or to print."""
    row = _find(db, access, assessment_id)
    if row.analysis.status != JobStatus.ready:
        raise HTTPException(409, "There is no report yet.")
    page = "sign-off" if row.agent == Agent.sign_off else row.agent
    address = f"{get_settings().public_url.rstrip('/')}/projects/{row.project_id}/{page}/{row.id}"
    return Response(
        assessment_report.to_html(row, access.project.name, address),
        media_type="text/html",
        headers={"Content-Disposition": f'attachment; filename="qamind-{page}-{row.number}.html"'},
    )


@router.get("/assessments/{assessment_id}/screens/{number}")
def get_page_picture(assessment_id: uuid.UUID, number: int, access: Viewer, db: Db) -> Response:
    """The page of the application, as a visual comparison saw it."""
    row = _find(db, access, assessment_id)
    if row.agent != Agent.visual or number not in row.settings["screens"]:
        raise HTTPException(404, "There is no such picture.")
    try:
        data = storage.get(f"{row.folder}{number}.png")
    except storage.NotFound:
        raise HTTPException(404, "There is no such picture.") from None
    return Response(data, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


# --- Acting on it -----------------------------------------------------------------------------------------


@router.post("/assessments/{assessment_id}/cancel", status_code=204)
def cancel(assessment_id: uuid.UUID, access: Editor, db: Db) -> None:
    row = _find(db, access, assessment_id)
    if row.analysis.status not in assessments.ACTIVE:
        raise HTTPException(409, "This has already ended.")
    assessments.stop(db, row)
    access.audit(db, f"{row.agent}.stopped", f"{row.number}: {row.title}")
    db.commit()
    assessments.forget_code(row)


@router.delete("/assessments/{assessment_id}", status_code=204)
def delete(assessment_id: uuid.UUID, access: Editor, db: Db) -> None:
    row = _find(db, access, assessment_id)
    if row.analysis.status in assessments.ACTIVE:
        raise HTTPException(409, "Stop this before you delete it.")
    if row.decision and access.role != "owner":
        raise HTTPException(403, "Only an owner can delete a release that was decided.")
    folder = row.folder
    access.audit(db, f"{row.agent}.deleted", f"{row.number}: {row.title}")
    db.delete(row)
    db.commit()
    storage.delete_folder(folder)


@router.post("/assessments/{assessment_id}/findings/{key}/bug")
def report_bug(assessment_id: uuid.UUID, key: str, access: Editor, db: Db) -> BugSummary:
    """A draft from a finding. The same finding gets one bug, also when a later scan repeats it."""
    row = _find(db, access, assessment_id)
    listed = (row.analysis.result or {}).get("findings", [])
    raw = next((f for f in listed if f["key"] == key), None)
    if raw is None:
        raise HTTPException(404, "Finding not found.")
    number = bugs.lock_project(db, access.project.id)
    signature = f"finding:{key}"
    if known := bugs.known_bugs(db, access.project.id).get(signature):
        return BugSummary.model_validate(known)
    f = Finding(**raw)
    name = f"{assessments.NAMES[Agent(row.agent)]} {row.number}"
    where = ", ".join(filter(None, (row.settings.get("app_url"), row.settings.get("api_url"))))
    severity = "low" if f.severity == "info" else f.severity
    bug = Bug(
        project_id=access.project.id,
        number=number,
        title=f.subject[:300],
        severity=severity,
        priority="high" if severity == "critical" else severity,
        environment="\n".join(
            filter(None, (f"Found by: {name}", f"Place: {f.place}" if f.place else "", where))
        ),
        actual=f.detail,
        root_cause=f.weakness,
        suggested_fix=f.recommendation,
        logs=f.evidence,
        signatures=[signature],
        engine=row.analysis.engine,
        created_by=access.user.id,
    )
    db.add(bug)
    access.audit(db, "bug.added", f"BUG-{number}: {bug.title}")
    db.commit()
    bugs.index(db, [bug])
    return BugSummary.model_validate(bug)


class DecisionIn(BaseModel):
    approved: bool
    note: str = Field("", max_length=5000)


@router.put("/assessments/{assessment_id}/decision")
def decide(assessment_id: uuid.UUID, body: DecisionIn, access: Owner, db: Db) -> AssessmentOut:
    """QAMind recommends, and a person decides. Going against the recommendation needs a reason."""
    row = _find(db, access, assessment_id)
    if row.agent != Agent.sign_off or row.analysis.status != JobStatus.ready:
        raise HTTPException(409, "There is no recommendation to decide on yet.")
    verdict = (row.analysis.result or {})["verdict"]
    note = body.note.strip()
    if not note and body.approved != (verdict == "go"):
        raise HTTPException(422, "Write down why, because this differs from the recommendation.")
    row.decision = {
        "approved": body.approved,
        "note": note,
        "by": access.user.name,
        "at": now().isoformat(),
    }
    access.audit(
        db, "sign_off.approved" if body.approved else "sign_off.rejected", f"{row.number}: {row.title}"
    )
    db.commit()
    return _out(db, row)
