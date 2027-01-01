"""Regression planning: what a change can break, and which tests to run for it."""

import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on

from app import changes
from app.agents.requirements.engines import current_name
from app.errors import PermanentError
from app.models import Agent, Analysis, Change, JobStatus, TestRun, Tracker
from app.routers.jobs import enqueue
from app.routers.runs import run_out
from app.schemas import ChangeOut, ChangeSummary, PlanOut
from app.security import Access, Db, Editor, Viewer
from app.tasks import plan_regression
from app.testing import runs

router = APIRouter(prefix="/projects/{project_id}/changes", tags=["regression planning"])


class ChangeIn(BaseModel):
    """Either the address of a change on GitHub, or a title and the diff itself."""

    url: str = Field("", max_length=1000)
    title: str = Field("", max_length=300)
    diff: str = ""

    @model_validator(mode="after")
    def _one(self) -> "ChangeIn":
        if bool(self.url.strip()) == bool(self.diff.strip()):
            raise ValueError("Give the address of a change on GitHub, or paste a diff.")
        return self


def _find(db: Db, access: Access, change_id: uuid.UUID) -> Change:
    change = db.get(Change, change_id)
    if change is None or change.project_id != access.project.id:
        raise HTTPException(404, "Change not found.")
    return change


def latest_plan(db: Db, change: Change) -> Analysis:
    query = select(Analysis).where(Analysis.change_id == change.id, Analysis.agent == Agent.regression)
    return db.scalars(query.order_by(Analysis.created_at.desc()).limit(1)).one()


def _out(db: Db, change: Change) -> ChangeOut:
    query = select(TestRun).where(TestRun.change_id == change.id).order_by(TestRun.number.desc())
    found = db.scalars(query).all()
    counts = runs.counts(db, [r.id for r in found])
    names = ("id", "number", "title", "url", "pipeline", "created_at", "files")
    return ChangeOut(
        **{k: getattr(change, k) for k in names},
        plan=PlanOut.model_validate(latest_plan(db, change)),
        runs=[run_out(r, counts[r.id]) for r in found],
    )


@router.get("")
def list_changes(access: Viewer, db: Db) -> list[ChangeSummary]:
    query = (
        select(Change, Analysis)
        .join(Analysis, Analysis.change_id == Change.id)
        .where(Change.project_id == access.project.id)
        .ext(distinct_on(Change.number))
        .order_by(Change.number.desc(), Analysis.created_at.desc())
        .limit(100)
    )
    found = []
    for change, plan in db.execute(query):
        result = plan.result
        found.append(
            ChangeSummary(
                **{k: getattr(change, k) for k in ("id", "number", "title", "url", "pipeline", "created_at")},
                status=plan.status,
                risk=result["risk"]["score"] if result else None,
                level=result["risk"]["level"] if result else None,
                chosen=sum(t["level"] != "optional" for t in result["tests"]) if result else None,
            )
        )
    return found


@router.post("", status_code=202)
def add_change(body: ChangeIn, access: Editor, db: Db) -> ChangeOut:
    title, text, url = body.title, body.diff, None
    try:
        if body.url.strip():
            tracker = db.get(Tracker, access.project.id)
            db.commit()  # don't hold a database connection while GitHub works
            found, text, url = changes.from_github(body.url, tracker)
            title = title.strip() or found
        change, plan = changes.add(
            db, access.project.id, current_name(), title, text, url=url, user_id=access.user.id
        )
    except PermanentError as exc:
        raise HTTPException(422, str(exc)) from None
    access.audit(db, "change.added", f"{change.number}: {change.title}")
    db.commit()
    enqueue(db, plan, plan_regression)
    return _out(db, change)


@router.get("/{change_id}")
def get_change(change_id: uuid.UUID, access: Viewer, db: Db) -> ChangeOut:
    return _out(db, _find(db, access, change_id))


@router.post("/{change_id}/plan", status_code=202)
def plan_again(change_id: uuid.UUID, access: Editor, db: Db) -> ChangeOut:
    """With the tests, results and feedback of today."""
    change = _find(db, access, change_id)
    db.refresh(change, with_for_update=True)  # two clicks must not start two plans
    if latest_plan(db, change).status in (JobStatus.queued, JobStatus.running):
        raise HTTPException(409, "This change is already being looked at.")
    plan = Analysis(
        project_id=access.project.id,
        change_id=change.id,
        agent=Agent.regression,
        engine=current_name(),
        created_by=access.user.id,
    )
    db.add(plan)
    db.commit()
    enqueue(db, plan, plan_regression)
    return _out(db, change)


@router.delete("/{change_id}", status_code=204)
def delete_change(change_id: uuid.UUID, access: Editor, db: Db) -> None:
    change = _find(db, access, change_id)
    access.audit(db, "change.deleted", f"{change.number}: {change.title}")
    db.delete(change)
    db.commit()
