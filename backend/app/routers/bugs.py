import logging
import re
import uuid

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from app import bugs, knowledge, learning, llm, storage, trackers
from app.agents.failures.graph import find_duplicates
from app.agents.requirements.engines import current_name
from app.errors import PermanentError
from app.models import (
    Agent,
    Analysis,
    Bug,
    BugStatus,
    Issue,
    JobStatus,
    Outcome,
    Project,
    RunStatus,
    TestResult,
    TestRun,
    Tracker,
    TrackerKind,
    now,
)
from app.routers.files import RangeHeader, serve
from app.routers.jobs import enqueue
from app.schemas import BugIn, BugOut, BugSummary, InvestigationOut, TrackerOut
from app.security import Access, Db, Editor, Owner, Viewer, encrypt
from app.tasks import investigate_failures, sync_tracker

log = logging.getLogger(__name__)
router = APIRouter(prefix="/projects/{project_id}", tags=["bugs"])

_ACTIVE = [JobStatus.queued, JobStatus.running]
_CLOSED = {BugStatus.fixed, BugStatus.rejected}


def _find(db: Db, access: Access, bug_id: uuid.UUID, lock: bool = False) -> Bug:
    bug = db.get(Bug, bug_id, with_for_update=lock)
    if bug is None or bug.project_id != access.project.id:
        raise HTTPException(404, "Bug not found.")
    return bug


def _summary(bug: Bug, kind: type[BugSummary] = BugSummary):
    out = kind.model_validate(bug)
    out.duplicate = max((m["probability"] for m in bug.matches or []), default=None)
    return out


# --- Investigations ---------------------------------------------------------------------------------------


def start_investigation(
    db: Db, project_id: uuid.UUID, run_id: uuid.UUID, user_id: uuid.UUID | None
) -> Analysis:
    """The caller commits and queues it."""
    db.execute(select(Project.id).where(Project.id == project_id).with_for_update())
    run = db.get(TestRun, run_id)
    if run is None or run.project_id != project_id:
        raise HTTPException(404, "Test run not found.")
    if run.status in (RunStatus.queued, RunStatus.running):
        raise HTTPException(409, "Wait until this run has finished.")
    problems = db.scalar(
        select(func.count())
        .select_from(TestResult)
        .where(TestResult.run_id == run.id)
        .where(TestResult.outcome.in_([Outcome.failed, Outcome.blocked]) | (TestResult.attempts > 1))
    )
    if not problems:
        raise HTTPException(409, "Nothing failed in this run.")
    # One at a time in a project, so that two of them can't report the same defect.
    active = db.scalar(
        select(Analysis.id)
        .where(Analysis.project_id == project_id, Analysis.agent == Agent.failures)
        .where(Analysis.status.in_(_ACTIVE))
        .limit(1)
    )
    if active:
        raise HTTPException(
            409, "An investigation is already running in this project. Wait until it is done."
        )
    row = Analysis(
        project_id=project_id,
        run_id=run.id,
        agent=Agent.failures,
        engine=current_name(),
        created_by=user_id,
    )
    db.add(row)
    return row


@router.post("/runs/{run_id}/investigations", status_code=202)
def investigate(run_id: uuid.UUID, access: Editor, db: Db) -> InvestigationOut:
    """Find out why tests failed, and write bug reports for the defects among them."""
    row = start_investigation(db, access.project.id, run_id, access.user.id)
    access.audit(db, "run.investigated", f"Run {db.get_one(TestRun, run_id).number}")
    db.commit()
    enqueue(db, row, investigate_failures)
    return InvestigationOut.model_validate(row)


@router.get("/runs/{run_id}/investigations/latest")
def latest_investigation(run_id: uuid.UUID, access: Viewer, db: Db) -> InvestigationOut | None:
    found = db.scalar(
        select(Analysis)
        .where(Analysis.project_id == access.project.id, Analysis.run_id == run_id)
        .where(Analysis.agent == Agent.failures)
        .order_by(Analysis.created_at.desc())
        .limit(1)
    )
    return InvestigationOut.model_validate(found) if found else None


# --- Bugs -------------------------------------------------------------------------------------------------


class StatusIn(BaseModel):
    status: BugStatus


@router.get("/bugs")
def list_bugs(access: Viewer, db: Db) -> list[BugSummary]:
    query = select(Bug).where(Bug.project_id == access.project.id).order_by(Bug.number.desc())
    return [_summary(b) for b in db.scalars(query)]


@router.post("/bugs", status_code=201)
def create_bug(body: BugIn, access: Editor, db: Db) -> BugOut:
    number = bugs.lock_project(db, access.project.id)
    bug = Bug(
        project_id=access.project.id,
        number=number,
        status=BugStatus.confirmed,
        created_by=access.user.id,
        **body.model_dump(),
    )
    db.add(bug)
    access.audit(db, "bug.added", f"BUG-{number}: {bug.title}")
    db.commit()
    bugs.index(db, [bug])
    return _summary(bug, BugOut)


@router.get("/bugs/{bug_id}")
def get_bug(bug_id: uuid.UUID, access: Viewer, db: Db) -> BugOut:
    return _summary(_find(db, access, bug_id), BugOut)


@router.put("/bugs/{bug_id}")
def update_bug(bug_id: uuid.UUID, body: BugIn, access: Editor, db: Db) -> BugOut:
    bug = _find(db, access, bug_id, lock=True)
    if bug.engine and body.severity != bug.severity:
        learning.judge(
            db,
            access.project.id,
            "failures",
            f"“{body.title}” had the severity {bug.severity}",
            None,
            f"A person made it {body.severity}.",
            access.user.id,
            key=f"severity {bug.id}",
        )
    if body.root_cause != bug.root_cause:
        bug.confidence = None  # it was the agent's estimate, for the agent's cause
    for name, value in body.model_dump().items():
        setattr(bug, name, value)
    access.audit(db, "bug.changed", f"BUG-{bug.number}: {bug.title}")
    db.commit()
    bugs.index(db, [bug])
    return _summary(bug, BugOut)


@router.put("/bugs/{bug_id}/status")
def set_status(bug_id: uuid.UUID, body: StatusIn, access: Editor, db: Db) -> BugOut:
    bug = _find(db, access, bug_id, lock=True)
    if (body.status in _CLOSED) != (bug.status in _CLOSED):
        bug.closed_at = now() if body.status in _CLOSED else None
    bug.status = body.status
    access.audit(db, f"bug.{body.status}", f"BUG-{bug.number}: {bug.title}")
    db.commit()
    return _summary(bug, BugOut)


@router.delete("/bugs/{bug_id}", status_code=204)
def delete_bug(bug_id: uuid.UUID, access: Editor, db: Db) -> None:
    bug = _find(db, access, bug_id)
    folder = bug.folder
    access.audit(db, "bug.deleted", f"BUG-{bug.number}: {bug.title}")
    db.delete(bug)
    db.commit()
    storage.delete_folder(folder)
    knowledge.remove_issues([bug_id])


@router.get("/bugs/{bug_id}/files/{name}")
def get_file(bug_id: uuid.UUID, name: str, access: Viewer, db: Db, part: RangeHeader = None) -> Response:
    return serve(_find(db, access, bug_id).folder, name, part)


@router.get("/bugs/{bug_id}/export.md")
def export(bug_id: uuid.UUID, access: Viewer, db: Db) -> Response:
    bug = _find(db, access, bug_id)
    return Response(
        bugs.to_markdown(bug),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="bug-{bug.number}.md"'},
    )


@router.post("/bugs/{bug_id}/duplicates")
def check_duplicates(bug_id: uuid.UUID, access: Editor, db: Db) -> BugOut:
    """Compare with the other bugs, and with the issues that were copied from the tracker."""
    bug = _find(db, access, bug_id)
    title, text, project_id = bug.title, bugs.text_of(bug), bug.project_id
    lessons = learning.lessons(db, project_id, Agent.failures)
    db.commit()  # don't hold a database connection while the model works
    try:
        with learning.using(lessons):
            (matches,), _ = find_duplicates(
                [(title, text)],
                lambda t: bugs.find_similar(project_id, t, leave_out=bug_id),
                use_model=llm.model_name() is not None,
            )
    except PermanentError as exc:
        raise HTTPException(502, str(exc)) from None
    except llm.ModelOutputError:
        raise HTTPException(502, "The AI model gave an unusable answer. Try again.") from None
    bug = _find(db, access, bug_id, lock=True)
    bug.matches = matches
    db.commit()
    return _summary(bug, BugOut)


# --- Issue tracker ----------------------------------------------------------------------------------------


class TrackerIn(BaseModel):
    kind: TrackerKind
    address: str = Field(max_length=500)
    project: str = Field("", max_length=100)
    email: str = Field("", max_length=320)
    token: str = Field(min_length=5, max_length=2000)


class SentBug(BaseModel):
    bug: BugOut
    note: str | None


def _tracker_out(db: Db, tracker: Tracker) -> TrackerOut:
    count = db.scalar(select(func.count()).select_from(Issue).where(Issue.project_id == tracker.project_id))
    fields = {
        k: getattr(tracker, k) for k in ("kind", "site", "place", "email", "status", "error", "synced_at")
    }
    return TrackerOut(**fields, name=trackers.NAMES[TrackerKind(tracker.kind)], issues=count or 0)


@router.get("/tracker")
def get_tracker(access: Viewer, db: Db) -> TrackerOut | None:
    tracker = db.get(Tracker, access.project.id)
    return _tracker_out(db, tracker) if tracker else None


def _forget_issues(db: Db, project_id: uuid.UUID) -> list[uuid.UUID]:
    return list(db.scalars(delete(Issue).where(Issue.project_id == project_id).returning(Issue.id)))


def _copy_issues(db: Db, tracker: Tracker) -> None:
    try:
        sync_tracker.send(str(tracker.project_id))
    except Exception:
        log.exception("could not queue sync_tracker")
        tracker.status = JobStatus.failed
        tracker.error = "The job queue is not available. Try again in a moment."
        db.commit()


@router.put("/tracker")
def connect_tracker(body: TrackerIn, access: Owner, db: Db) -> TrackerOut:
    """The token is stored encrypted and never sent back."""
    try:
        site, place = trackers.parse_address(body.kind, body.address, body.project.strip())
    except PermanentError as exc:
        raise HTTPException(422, str(exc)) from None
    if body.kind == TrackerKind.jira and not re.fullmatch(r"\S+@\S+", body.email.strip()):
        raise HTTPException(422, "Give the email address of the Atlassian account that the token belongs to.")
    old = db.get(Tracker, access.project.id, with_for_update=True)
    gone = []
    if old and (old.kind, old.site, old.place) != (body.kind, site, place):
        gone = _forget_issues(db, access.project.id)
    tracker = old or Tracker(project_id=access.project.id)
    tracker.kind, tracker.site, tracker.place = body.kind, site, place
    tracker.email = body.email.strip() if body.kind == TrackerKind.jira else ""
    tracker.token = encrypt(body.token.strip())
    tracker.status, tracker.error = JobStatus.queued, None
    db.add(tracker)
    access.audit(db, "tracker.connected", f"{trackers.NAMES[body.kind]}, {place}")
    db.commit()
    knowledge.remove_issues(gone)
    _copy_issues(db, tracker)
    return _tracker_out(db, tracker)


@router.post("/tracker/sync", status_code=202)
def sync(access: Editor, db: Db) -> TrackerOut:
    tracker = db.get(Tracker, access.project.id, with_for_update=True)
    if tracker is None:
        raise HTTPException(404, "No issue tracker is connected.")
    tracker.status, tracker.error = JobStatus.queued, None
    db.commit()
    _copy_issues(db, tracker)
    return _tracker_out(db, tracker)


@router.delete("/tracker", status_code=204)
def disconnect_tracker(access: Owner, db: Db) -> None:
    tracker = db.get(Tracker, access.project.id)
    if tracker is None:
        return
    db.delete(tracker)
    gone = _forget_issues(db, access.project.id)
    access.audit(db, "tracker.disconnected", trackers.NAMES[TrackerKind(tracker.kind)])
    db.commit()
    knowledge.remove_issues(gone)


@router.post("/bugs/{bug_id}/send")
def send(bug_id: uuid.UUID, access: Editor, db: Db) -> SentBug:
    """Create an issue in the project's tracker."""
    tracker = db.get(Tracker, access.project.id)
    if tracker is None:
        raise HTTPException(409, "Connect an issue tracker first. An owner of this project can do that.")
    bug = _find(db, access, bug_id, lock=True)  # two clicks must not create two issues
    if bug.external_key:
        raise HTTPException(409, f"This bug was already sent as {bug.external_key}.")
    files = {}
    for name in bug.files:
        try:
            files[name] = storage.get(bug.folder + name)
        except storage.NotFound:
            continue
    try:
        sent = trackers.send(tracker, bug.title, bug.severity, bug.priority, bugs.sections(bug), files)
    except PermanentError as exc:
        raise HTTPException(502, str(exc)) from None
    bug.external_key, bug.external_url = sent.key, sent.url
    if bug.status == BugStatus.draft:
        bug.status = BugStatus.confirmed
    access.audit(db, "bug.sent", f"BUG-{bug.number} as {sent.key}: {bug.title}")
    db.commit()
    return SentBug(bug=_summary(bug, BugOut), note=sent.note)
