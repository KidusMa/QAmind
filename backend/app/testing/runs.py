"""Starting a test run, and reporting on one. Used by people and by build pipelines."""

import uuid
from xml.etree import ElementTree

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import PermanentError
from app.models import Outcome, Project, RunStatus, TestCase, TestEnvironment, TestResult, TestRun, now


def create(
    db: Session,
    project_id: uuid.UUID,
    ids: list[uuid.UUID],
    include_changes: bool,
    retries: int,
    parallel: int,
    change_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    pipeline: str | None = None,
) -> TestRun:
    """The tests run in the order of `ids`. The caller commits and queues the run."""
    db.execute(select(Project.id).where(Project.id == project_id).with_for_update())  # for the number
    query = select(TestCase).where(TestCase.project_id == project_id, TestCase.id.in_(ids))
    found = {c.id: c for c in db.scalars(query)}
    cases = [found[i] for i in dict.fromkeys(ids) if i in found]
    cases = [c for c in cases if c.script and (include_changes or not c.changes_data)]
    if not cases:
        raise PermanentError(
            "None of these tests can run. They are manual, or they change data and you left those out."
        )
    environment = db.get(TestEnvironment, project_id)
    app_url, api_url = (environment.app_url, environment.api_url) if environment else (None, None)
    types = {c.script["type"] for c in cases if c.script}
    if "browser" in types and not app_url:
        raise PermanentError("Set the address of the application first, under “Where tests run”.")
    if "api" in types and not api_url:
        raise PermanentError("Set the address of the API first, under “Where tests run”.")
    last = db.scalar(select(func.max(TestRun.number)).where(TestRun.project_id == project_id)) or 0
    run = TestRun(
        project_id=project_id,
        number=last + 1,
        app_url=app_url,
        api_url=api_url,
        retries=retries,
        parallel=parallel,
        change_id=change_id,
        created_by=user_id,
        pipeline=pipeline,
    )
    run.results = [
        TestResult(
            position=n, test_case_id=c.id, number=c.number, title=c.title, category=c.category, script=c.script
        )
        for n, c in enumerate(cases)
    ]  # fmt: skip
    db.add(run)
    return run


def cancel(run: TestRun) -> None:
    """Tests that are under way finish. The others are skipped. The caller holds the row and commits."""
    if run.status == RunStatus.queued:
        run.finished_at = now()
        for result in run.results:
            result.outcome = Outcome.skipped
    run.status = RunStatus.cancelled


def counts(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[Outcome, int]]:
    result: dict[uuid.UUID, dict[Outcome, int]] = {i: {} for i in ids}
    for run_id, outcome, count in db.execute(
        select(TestResult.run_id, TestResult.outcome, func.count())
        .where(TestResult.run_id.in_(ids))
        .group_by(TestResult.run_id, TestResult.outcome)
    ):
        result[run_id][Outcome(outcome)] = count
    return result


def to_junit(run: TestRun) -> bytes:
    """The format that CI servers and test management tools read."""
    results = run.results
    total = {o: sum(r.outcome == o for r in results) for o in Outcome}
    suite = ElementTree.Element(
        "testsuite",
        name=f"QAMind run {run.number}",
        tests=str(len(results)),
        failures=str(total[Outcome.failed]),
        errors=str(total[Outcome.blocked]),
        skipped=str(total[Outcome.skipped]),
        time=f"{sum(r.duration_ms or 0 for r in results) / 1000:.3f}",
        timestamp=run.created_at.strftime("%Y-%m-%dT%H:%M:%S"),
    )
    for r in results:
        case = ElementTree.SubElement(
            suite,
            "testcase",
            classname=r.category,
            name=f"TC-{r.number}: {r.title}",
            time=f"{(r.duration_ms or 0) / 1000:.3f}",
        )
        if tag := {Outcome.failed: "failure", Outcome.blocked: "error", Outcome.skipped: "skipped"}.get(
            Outcome(r.outcome)
        ):
            # XML can't hold control characters, and an application's answer may.
            message = "".join(c for c in r.message or "" if c.isprintable() or c in "\n\t")
            ElementTree.SubElement(case, tag, message=message)
    return ElementTree.tostring(suite, encoding="utf-8", xml_declaration=True)
