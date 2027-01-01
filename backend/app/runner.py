"""Playwright Execution Agent, and the capture for the Visual Validation Agent. Run with `dramatiq app.runner --queues runs`, in the image that has a browser.

The API imports this module to queue runs, so nothing heavy is imported at the top.
"""

import logging
import tempfile
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import dramatiq
from pydantic import TypeAdapter
from sqlalchemy import select, update

from app import storage
from app.db import new_session
from app.logs import configure_logging
from app.models import (
    AgentStep,
    Analysis,
    Assessment,
    Design,
    JobStatus,
    Outcome,
    RunStatus,
    TestEnvironment,
    TestResult,
    TestRun,
    now,
)
from app.queue import broker  # noqa: F401  (actors register on it)
from app.security import read_variables
from app.testing import execute
from app.testing.script import Script, parse_line

log = logging.getLogger(__name__)
configure_logging()

_SCRIPT = TypeAdapter(Script)
_HOURS = 3


@dramatiq.actor(queue_name="runs", time_limit=_HOURS * 3_600_000, max_retries=0)
def run_tests(run_id: str) -> None:
    with new_session() as db:
        run = db.get(TestRun, uuid.UUID(run_id), with_for_update=True)
        # “running” means that an earlier runner stopped halfway. The tests it finished are kept.
        if run is None or run.status not in (RunStatus.queued, RunStatus.running):
            return
        run.status, run.started_at = RunStatus.running, run.started_at or now()
        environment = db.get(TestEnvironment, run.project_id)
        variables = read_variables(environment.variables if environment else None)
        waiting = db.scalars(
            select(TestResult.id)
            .where(TestResult.run_id == run.id, TestResult.outcome.in_([Outcome.waiting, Outcome.running]))
            .order_by(TestResult.position)
        ).all()
        target = execute.Target(run.app_url, run.api_url, variables)
        folder, parallel, retries = run.folder, run.parallel, run.retries
        db.commit()

    values: dict = {"status": RunStatus.done}
    try:
        with ThreadPoolExecutor(parallel) as pool:
            list(pool.map(lambda r: _run_one(uuid.UUID(run_id), r, target, retries, folder), waiting))
    except Exception:
        log.exception("run %s broke down", run_id)
        values = {
            "status": RunStatus.failed,
            "error": "The run stopped because of a problem in QAMind. See the runner's log.",
        }
    with new_session() as db:
        found = db.execute(update(TestRun).where(TestRun.id == uuid.UUID(run_id)).values(finished_at=now()))
        db.execute(
            update(TestRun)
            .where(TestRun.id == uuid.UUID(run_id), TestRun.status == RunStatus.running)
            .values(**values)
        )
        db.execute(
            update(TestResult)
            .where(TestResult.run_id == uuid.UUID(run_id))
            .where(TestResult.outcome.in_([Outcome.waiting, Outcome.running]))
            .values(outcome=Outcome.skipped)
        )
        db.commit()
    if found.rowcount == 0:  # deleted while it ran
        storage.delete_folder(folder)


def _run_one(
    run_id: uuid.UUID, result_id: uuid.UUID, target: execute.Target, retries: int, folder: str
) -> None:
    with new_session() as db:
        if db.scalar(select(TestRun.status).where(TestRun.id == run_id)) != RunStatus.running:
            return  # cancelled or deleted
        row = db.get(TestResult, result_id)
        if row is None:
            return
        script = _SCRIPT.validate_python(row.script)
        row.outcome = Outcome.running
        db.commit()

    earlier: list[str] = []  # what went wrong in attempts before the last
    for attempt in range(1, retries + 2):
        with tempfile.TemporaryDirectory() as temporary:
            try:
                result = execute.run(script, target, Path(temporary))
            except Exception:  # one test must not end the run
                log.exception("test %s broke down", result_id)
                result = execute.Result("blocked", "This test broke down in QAMind. See the runner's log.")
            if result.outcome == "failed" and attempt <= retries:
                earlier.append(result.message or "")
                continue
            for name, path in result.files.items():
                storage.put(f"{folder}{result_id}/{name}", path.read_bytes())
        break
    if earlier:
        result.detail["earlier"] = earlier
    log.info("test %s %s in %d ms", result_id, result.outcome, result.duration_ms)
    with new_session() as db:
        db.execute(
            update(TestResult)
            .where(TestResult.id == result_id)
            .values(
                outcome=Outcome(result.outcome),
                attempts=attempt,
                message=result.message,
                duration_ms=result.duration_ms,
                detail=result.detail,
                files=list(result.files),
            )
        )
        db.commit()


# --- Visual comparison ------------------------------------------------------------------------------------


class _Stopped(Exception):
    pass


@dramatiq.actor(queue_name="runs", time_limit=30 * 60_000, max_retries=0)
def compare_visually(analysis_id: str) -> None:
    """Open a page at the size of each screen of a design, and measure what is different."""
    from app.agents.design.snapshot import Snapshot

    key = uuid.UUID(analysis_id)
    with new_session() as db:
        analysis = db.get(Analysis, key, with_for_update=True)
        # “running” means that an earlier runner stopped halfway. It starts again.
        if analysis is None or analysis.status not in (JobStatus.queued, JobStatus.running):
            return
        analysis.status = JobStatus.running
        row = db.get_one(Assessment, analysis.assessment_id)
        design = db.get(Design, uuid.UUID(row.settings["design_id"]))
        environment = db.get(TestEnvironment, analysis.project_id)
        variables = read_variables(environment.variables if environment else None)
        target = execute.Target(environment.app_url if environment else None, None, variables)
        settings, folder = row.settings, row.folder
        source = f"{design.folder}{settings['import']}/snapshot.json" if design else None
        db.execute(
            update(AgentStep)
            .where(AgentStep.analysis_id == key, AgentStep.status == JobStatus.running)
            .values(status=JobStatus.failed, finished_at=now())
        )
        db.commit()
    try:
        if source is None:
            raise execute.Blocked("This design was deleted.")
        snapshot = Snapshot.model_validate_json(storage.get(source))
        report = _compare(key, settings, snapshot, target, folder)
        values = {"status": JobStatus.ready, "result": report, "error": None}
    except _Stopped:
        storage.delete_folder(folder)  # nobody will look at the screenshots
        return
    except storage.NotFound:
        values = {"status": JobStatus.failed, "error": "This import of the design is no longer stored."}
    except (execute.Failed, execute.Blocked) as exc:
        values = {"status": JobStatus.failed, "error": target.hide(str(exc))}
    except Exception:
        log.exception("visual comparison %s broke down", analysis_id)
        error = "The comparison stopped because of a problem in QAMind. See the runner's log."
        values = {"status": JobStatus.failed, "error": error}
    with new_session() as db:
        query = update(Analysis).where(Analysis.id == key, Analysis.status == JobStatus.running)
        db.execute(query.values(**values, finished_at=now()))
        db.commit()


def _compare(key: uuid.UUID, settings: dict, snapshot, target: execute.Target, folder: str) -> dict:
    from app.agents.visual.compare import Compared, compare
    from app.testing.capture import capture

    steps = [parse_line(line) for line in settings["steps"]]
    compared = []
    for number in settings["screens"]:
        screen = snapshot.screens[number - 1]
        with _step(key, "capture") as detail, tempfile.TemporaryDirectory() as temporary:
            detail |= {"screen": screen.name, "width": round(screen.width), "height": round(screen.height)}
            file = Path(temporary) / "page.png"
            page = capture(settings["path"], steps, target, round(screen.width), round(screen.height), file)
            storage.put(f"{folder}{number}.png", file.read_bytes())
            detail["things"] = len(page.units)
        compared.append(Compared(number, screen, page))
    with _step(key, "compare") as detail:
        report = compare(compared, settings["check_words"])
        detail |= {
            "things": sum(s.things for s in report.screens),
            "matched": sum(s.found for s in report.screens),
            "findings": len(report.findings),
        }
    return report.model_dump(mode="json")


@contextmanager
def _step(analysis_id: uuid.UUID, name: str) -> Iterator[dict]:
    """A line in the agent log. Raises when someone stopped or deleted the comparison."""
    with new_session() as db:
        # Locked, so that it can't be deleted between the look and the new line.
        query = select(Analysis.status).where(Analysis.id == analysis_id).with_for_update()
        if db.scalar(query) != JobStatus.running:
            raise _Stopped
        step = AgentStep(analysis_id=analysis_id, name=name, status=JobStatus.running)
        db.add(step)
        db.commit()
        step_id = step.id
    detail: dict = {}
    status = JobStatus.failed
    try:
        yield detail
        status = JobStatus.ready
    finally:
        with new_session() as db:
            query = update(AgentStep).where(AgentStep.id == step_id, AgentStep.status == JobStatus.running)
            db.execute(query.values(status=status, detail=detail, finished_at=now()))
            db.commit()
