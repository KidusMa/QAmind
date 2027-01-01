import json
import uuid
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Response
from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import defer

from app import storage
from app.config import get_settings
from app.errors import PermanentError
from app.models import Change, Outcome, RunStatus, TestEnvironment, TestResult, TestRun
from app.routers.files import RangeHeader, serve
from app.routers.jobs import enqueue
from app.runner import run_tests
from app.schemas import EnvironmentOut, ResultOut, ResultSummary, RunOut
from app.security import Access, Db, Editor, Owner, Viewer, encrypt, read_variables
from app.testing import report, runs

router = APIRouter(prefix="/projects/{project_id}", tags=["test runs"])


def _address(value: str) -> str:
    value = value.strip().rstrip("/")
    if not value:
        return ""
    parts = urlsplit(value)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.query
        or parts.fragment
        or parts.username
    ):
        raise ValueError("Give an address such as https://test.example.com")
    return value


Address = Annotated[str, StringConstraints(max_length=500), AfterValidator(_address)]
VariableName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][\w-]*$", max_length=100)]


class EnvironmentIn(BaseModel):
    app_url: Address = ""
    api_url: Address = ""


class VariableIn(BaseModel):
    value: str = Field(min_length=1, max_length=5000)


class RunIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=1000)
    include_changes: bool = Field(False, description="Also run tests that create, change or delete data.")
    retries: int = Field(0, ge=0, le=2)
    parallel: int = Field(2, ge=1, le=4)
    change_id: uuid.UUID | None = Field(None, description="The change that these tests were chosen for.")


# --- Where tests run --------------------------------------------------------------------------------------


@router.get("/test-environment")
def get_environment(access: Viewer, db: Db) -> EnvironmentOut:
    found = db.get(TestEnvironment, access.project.id)
    if found is None:
        return EnvironmentOut(app_url=None, api_url=None, variables=[])
    names = sorted(read_variables(found.variables))
    return EnvironmentOut(app_url=found.app_url, api_url=found.api_url, variables=names)


def _environment(db: Db, access: Access) -> TestEnvironment:
    found = db.get(TestEnvironment, access.project.id, with_for_update=True)
    if found is None:
        found = TestEnvironment(project_id=access.project.id)
        db.add(found)
    return found


@router.put("/test-environment", status_code=204)
def set_environment(body: EnvironmentIn, access: Owner, db: Db) -> None:
    found = _environment(db, access)
    found.app_url, found.api_url = body.app_url or None, body.api_url or None
    access.audit(db, "environment.changed", ", ".join(filter(None, (found.app_url, found.api_url))))
    db.commit()


@router.put("/test-environment/variables/{name}", status_code=204)
def set_variable(name: VariableName, body: VariableIn, access: Owner, db: Db) -> None:
    """Values are stored encrypted and never sent back."""
    found = _environment(db, access)
    found.variables = encrypt(json.dumps(read_variables(found.variables) | {name: body.value}))
    access.audit(db, "variable.set", name)
    db.commit()


@router.delete("/test-environment/variables/{name}", status_code=204)
def delete_variable(name: str, access: Owner, db: Db) -> None:
    found = _environment(db, access)
    left = {k: v for k, v in read_variables(found.variables).items() if k != name}
    found.variables = encrypt(json.dumps(left))
    access.audit(db, "variable.deleted", name)
    db.commit()


# --- Runs -------------------------------------------------------------------------------------------------


def run_out(run: TestRun, counts: dict[Outcome, int]) -> RunOut:
    fields = {k: getattr(run, k) for k in RunOut.model_fields if k != "counts"}
    return RunOut(**fields, counts=counts)


def _find(db: Db, access: Access, run_id: uuid.UUID) -> TestRun:
    run = db.get(TestRun, run_id)
    if run is None or run.project_id != access.project.id:
        raise HTTPException(404, "Test run not found.")
    return run


@router.get("/runs")
def list_runs(access: Viewer, db: Db) -> list[RunOut]:
    query = select(TestRun).where(TestRun.project_id == access.project.id).order_by(TestRun.number.desc())
    found = db.scalars(query.limit(100)).all()
    counts = runs.counts(db, [r.id for r in found])
    return [run_out(r, counts[r.id]) for r in found]


@router.post("/runs", status_code=202)
def start_run(body: RunIn, access: Editor, db: Db) -> RunOut:
    if (
        body.change_id
        and db.scalar(select(Change.project_id).filter_by(id=body.change_id)) != access.project.id
    ):
        raise HTTPException(404, "Change not found.")
    try:
        run = runs.create(db, access.project.id, **body.model_dump(), user_id=access.user.id)
    except PermanentError as exc:
        raise HTTPException(409, str(exc)) from None
    total = len(run.results)
    access.audit(db, "run.started", f"Run {run.number}, {total} tests")
    db.commit()
    enqueue(db, run, run_tests)
    return run_out(run, {Outcome.waiting: total})


@router.get("/runs/{run_id}")
def get_run(run_id: uuid.UUID, access: Viewer, db: Db) -> RunOut:
    run = _find(db, access, run_id)
    return run_out(run, runs.counts(db, [run.id])[run.id])


@router.get("/runs/{run_id}/results")
def list_results(run_id: uuid.UUID, access: Viewer, db: Db) -> list[ResultSummary]:
    run = _find(db, access, run_id)
    query = (
        select(TestResult)
        .where(TestResult.run_id == run.id)
        .order_by(TestResult.position)
        .options(defer(TestResult.detail))
    )
    return [ResultSummary.model_validate(r) for r in db.scalars(query)]


@router.get("/runs/{run_id}/results/{result_id}")
def get_result(run_id: uuid.UUID, result_id: uuid.UUID, access: Viewer, db: Db) -> ResultOut:
    run = _find(db, access, run_id)
    result = db.get(TestResult, result_id)
    if result is None or result.run_id != run.id:
        raise HTTPException(404, "Result not found.")
    return ResultOut.model_validate(result)


@router.get("/runs/{run_id}/results/{result_id}/{name}")
def get_file(
    run_id: uuid.UUID, result_id: uuid.UUID, name: str, access: Viewer, db: Db, part: RangeHeader = None
) -> Response:
    return serve(f"{_find(db, access, run_id).folder}{result_id}/", name, part)


@router.post("/runs/{run_id}/cancel", status_code=204)
def cancel_run(run_id: uuid.UUID, access: Editor, db: Db) -> None:
    """Tests that are under way finish. The others are skipped."""
    run = _find(db, access, run_id)
    db.refresh(run, with_for_update=True)
    if run.status not in (RunStatus.queued, RunStatus.running):
        raise HTTPException(409, "This run has already ended.")
    runs.cancel(run)
    access.audit(db, "run.cancelled", f"Run {run.number}")
    db.commit()


@router.delete("/runs/{run_id}", status_code=204)
def delete_run(run_id: uuid.UUID, access: Editor, db: Db) -> None:
    run = _find(db, access, run_id)
    if run.status in (RunStatus.queued, RunStatus.running):
        raise HTTPException(409, "Stop this run before you delete it.")
    folder = run.folder
    access.audit(db, "run.deleted", f"Run {run.number}")
    db.delete(run)
    db.commit()
    storage.delete_folder(folder)


@router.get("/runs/{run_id}/report.html")
def get_report(run_id: uuid.UUID, access: Viewer, db: Db) -> Response:
    """The report as one file for people. Build pipelines get theirs as JUnit XML, in app/routers/ci.py."""
    run = _find(db, access, run_id)

    def screenshot(result: TestResult) -> bytes | None:
        try:
            return storage.get(f"{run.folder}{result.id}/screenshot.png")
        except storage.NotFound:
            return None

    address = f"{get_settings().public_url.rstrip('/')}/projects/{run.project_id}/runs/{run.id}"
    return Response(
        report.to_html(run, access.project.name, address, screenshot),
        media_type="text/html",
        headers={"Content-Disposition": f'attachment; filename="qamind-run-{run.number}.html"'},
    )
