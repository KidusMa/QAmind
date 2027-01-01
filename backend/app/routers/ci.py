"""What a build pipeline can do with a key: plan tests for a change, run tests, and read the outcome.

`app/ci_client.py` uses these. Addresses and secrets of the test environment stay in the project's settings, so a key
can't send requests anywhere else.
"""

import uuid
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app import changes, release
from app.agents.requirements.engines import current_name
from app.config import get_settings
from app.errors import PermanentError
from app.models import (
    ApiKey,
    AuditEvent,
    Change,
    JobStatus,
    Outcome,
    RunStatus,
    TestCase,
    TestResult,
    TestRun,
    now,
)
from app.routers.bugs import start_investigation
from app.routers.changes import latest_plan
from app.routers.jobs import enqueue
from app.runner import run_tests
from app.security import Db, hash_token
from app.tasks import investigate_failures, plan_regression
from app.testing import runs

router = APIRouter(prefix="/ci", tags=["build pipelines"])


def _key(db: Db, authorization: Annotated[str, Header()] = "") -> ApiKey:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        key = db.scalar(select(ApiKey).where(ApiKey.token_hash == hash_token(token.strip())))
        if key:
            key.last_used_at = now()
            db.commit()
            return key
    raise HTTPException(401, "This key isn't valid. An owner of the project can create one under Settings.")


Key = Annotated[ApiKey, Depends(_key)]


def _audit(db: Db, key: ApiKey, action: str, target: str) -> None:
    db.add(
        AuditEvent(
            project_id=key.project_id, action=action, target=f"{target}, with the key {key.name}"[:400]
        )
    )


def _address(key: ApiKey, rest: str) -> str:
    return f"{get_settings().public_url.rstrip('/')}/projects/{key.project_id}/{rest}"


class ChangeIn(BaseModel):
    title: str = Field("", max_length=1000)
    diff: str
    url: str | None = Field(None, max_length=1000, pattern=r"^https?://")


class ChangeState(BaseModel):
    id: uuid.UUID
    number: int
    status: JobStatus
    error: str | None
    address: str
    risk: int | None = None
    level: str | None = None
    must: int = 0
    should: int = 0


class RunIn(BaseModel):
    change_id: uuid.UUID | None = None
    tests: Literal["must", "should", "all"] = "should"
    include_changes: bool = False
    retries: int = Field(1, ge=0, le=2)
    parallel: int = Field(2, ge=1, le=4)


class Failed(BaseModel):
    test: str
    outcome: Outcome
    message: str | None


class RunState(BaseModel):
    id: uuid.UUID
    number: int
    status: RunStatus
    error: str | None
    address: str
    counts: dict[Outcome, int]
    passed: bool | None  # None while it runs
    reason: str
    note: str | None = None
    failed: list[Failed]


@router.get("/client.py")
def client() -> Response:
    """The script that pipelines run. It needs nothing but Python 3.9."""
    source = (Path(__file__).parents[1] / "ci_client.py").read_text(encoding="utf-8")
    return Response(source, media_type="text/x-python; charset=utf-8")


@router.post("/changes", status_code=202)
def add_change(body: ChangeIn, key: Key, db: Db) -> ChangeState:
    try:
        change, plan = changes.add(
            db, key.project_id, current_name(), body.title, body.diff, url=body.url, pipeline=key.name
        )
    except PermanentError as exc:
        raise HTTPException(422, str(exc)) from None
    _audit(db, key, "change.added", f"{change.number}: {change.title}")
    db.commit()
    enqueue(db, plan, plan_regression)
    return _change_state(db, key, change)


def _find_change(db: Db, key: ApiKey, change_id: uuid.UUID) -> Change:
    change = db.get(Change, change_id)
    if change is None or change.project_id != key.project_id:
        raise HTTPException(404, "Change not found.")
    return change


def _change_state(db: Db, key: ApiKey, change: Change) -> ChangeState:
    plan = latest_plan(db, change)
    state = ChangeState(
        id=change.id,
        number=change.number,
        status=plan.status,
        error=plan.error,
        address=_address(key, f"changes/{change.id}"),
    )
    if plan.result:
        state.risk, state.level = plan.result["risk"]["score"], plan.result["risk"]["level"]
        levels = [t["level"] for t in plan.result["tests"]]
        state.must, state.should = levels.count("must"), levels.count("should")
    return state


@router.get("/changes/{change_id}")
def get_change(change_id: uuid.UUID, key: Key, db: Db) -> ChangeState:
    return _change_state(db, key, _find_change(db, key, change_id))


@router.post("/runs", status_code=202)
def start_run(body: RunIn, key: Key, db: Db) -> RunState:
    """Without a usable plan, every test runs: a pipeline must not pass because nothing was chosen."""
    everything = list(
        db.scalars(select(TestCase.id).where(TestCase.project_id == key.project_id).order_by(TestCase.number))
    )
    ids, note = everything, None
    if body.change_id:
        plan = latest_plan(db, _find_change(db, key, body.change_id))
        if plan.status in (JobStatus.queued, JobStatus.running):
            raise HTTPException(409, "This change is still being looked at. Wait until its plan is ready.")
        if body.tests != "all":
            levels = {"must"} if body.tests == "must" else {"must", "should"}
            planned = plan.result["tests"] if plan.result else []
            runnable = {
                c.id for c in db.scalars(select(TestCase).where(TestCase.id.in_(everything)))
                if c.script and (body.include_changes or not c.changes_data)
            }  # fmt: skip
            ids = [i for t in planned if t["level"] in levels and (i := uuid.UUID(t["id"])) in runnable]
            if not ids:
                ids = everything
                note = "No test that can run here was chosen for this change, so every test runs."
    try:
        run = runs.create(
            db,
            key.project_id,
            ids,
            body.include_changes,
            body.retries,
            body.parallel,
            change_id=body.change_id,
            pipeline=key.name,
        )
    except PermanentError as exc:
        raise HTTPException(409, str(exc)) from None
    total = len(run.results)
    _audit(db, key, "run.started", f"Run {run.number}, {total} tests")
    db.commit()
    enqueue(db, run, run_tests)
    state = _run_state(db, key, run)
    state.note = note
    return state


def _find_run(db: Db, key: ApiKey, run_id: uuid.UUID) -> TestRun:
    run = db.get(TestRun, run_id)
    if run is None or run.project_id != key.project_id:
        raise HTTPException(404, "Test run not found.")
    return run


def _run_state(db: Db, key: ApiKey, run: TestRun) -> RunState:
    counts = runs.counts(db, [run.id])[run.id]
    active = run.status in (RunStatus.queued, RunStatus.running)
    passed, reason = None, "It is still running."
    failed = []
    if not active:
        passed, reason = release.judge_run(run, counts, release.gate_of(db, key.project_id))
        query = (
            select(TestResult.number, TestResult.title, TestResult.outcome, TestResult.message)
            .where(TestResult.run_id == run.id, TestResult.outcome.in_([Outcome.failed, Outcome.blocked]))
            .order_by(TestResult.position)
            .limit(50)
        )
        failed = [
            Failed(test=f"TC-{r.number}: {r.title}", outcome=r.outcome, message=r.message)
            for r in db.execute(query)
        ]
    return RunState(
        **{k: getattr(run, k) for k in ("id", "number", "status", "error")},
        address=_address(key, f"runs/{run.id}"),
        counts=counts,
        passed=passed,
        reason=reason,
        failed=failed,
    )


@router.get("/runs/{run_id}")
def get_run(run_id: uuid.UUID, key: Key, db: Db) -> RunState:
    return _run_state(db, key, _find_run(db, key, run_id))


@router.get("/runs/{run_id}/junit.xml")
def junit(run_id: uuid.UUID, key: Key, db: Db) -> Response:
    return Response(runs.to_junit(_find_run(db, key, run_id)), media_type="application/xml")


@router.post("/runs/{run_id}/investigations", status_code=202)
def investigate(run_id: uuid.UUID, key: Key, db: Db) -> dict[str, str]:
    """Look for the causes of the failures and write bug drafts. They appear on the page of the run."""
    row = start_investigation(db, key.project_id, run_id, None)
    _audit(db, key, "run.investigated", f"Run {_find_run(db, key, run_id).number}")
    db.commit()
    enqueue(db, row, investigate_failures)
    return {"status": "queued"}
