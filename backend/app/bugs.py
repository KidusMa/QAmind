"""Bug reports: finding similar ones, writing them out, and saving what an investigation found."""

import logging
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import knowledge, storage, trackers
from app.agents.failures import evidence
from app.agents.failures.graph import Known
from app.agents.failures.schema import Draft, Finding, Verdict
from app.db import new_session
from app.errors import PermanentError
from app.models import Bug, BugStatus, Issue, JobStatus, Project, TestRun, Tracker, now

log = logging.getLogger(__name__)

FILES = {"screenshot.png": "image/png", "video.webm": "video/webm"}


def text_of(bug: Bug) -> str:
    return "\n".join([bug.actual, bug.root_cause, *bug.steps])


def index(db: Session, bugs: list[Bug]) -> None:
    """Make bugs findable as duplicates. Without the index the reports are still there, so failing isn't fatal."""
    try:
        for bug in bugs:
            knowledge.index_issues(bug.project_id, {bug.id: f"{bug.title}\n{text_of(bug)}"})
    except Exception:
        log.exception("could not index bugs")


def find_similar(project_id: uuid.UUID, text: str, leave_out: uuid.UUID | None = None) -> list[Known]:
    ids = [i for i in knowledge.similar_issues(project_id, text, limit=7) if i != leave_out][:6]
    with new_session() as db:
        found: dict[uuid.UUID, Known] = {}
        for b in db.scalars(select(Bug).where(Bug.project_id == project_id, Bug.id.in_(ids))):
            found[b.id] = Known("bug", str(b.id), f"BUG-{b.number}", b.title, text_of(b), b.status, None)
        for i in db.scalars(select(Issue).where(Issue.project_id == project_id, Issue.id.in_(ids))):
            found[i.id] = Known("issue", str(i.id), i.key, i.title, i.body[:4000], i.state, i.url)
        sent = set(
            db.scalars(
                select(Bug.external_key).where(Bug.project_id == project_id, Bug.external_key.is_not(None))
            )
        )
    # A bug that was sent to the tracker is there as an issue too. Show it once, as the bug.
    return [found[i] for i in ids if i in found and not (found[i].kind == "issue" and found[i].key in sent)]


def sync_issues(project_id: uuid.UUID) -> str | None:
    """Copy the tracker's latest issues. Returns what went wrong, if anything did."""
    with new_session() as db:
        tracker = db.get(Tracker, project_id)
        if tracker is None:
            return None
        db.commit()  # don't hold a database connection while the tracker works
        where = (tracker.site, tracker.place)
        try:
            found = trackers.fetch(tracker)
            error = None
        except PermanentError as exc:
            found, error = [], str(exc)
        db.refresh(tracker, with_for_update=True)
        if (tracker.site, tracker.place) != where:
            return None  # connected to something else in the meantime
        changed: dict[uuid.UUID, str] = {}
        old = {i.key: i for i in db.scalars(select(Issue).where(Issue.project_id == project_id))}
        for f in found:
            values = {"title": f.title, "body": f.body[:20_000], "state": f.state, "url": f.url}
            row = old.get(f.key)
            if row is None:
                query = insert(Issue).values(id=uuid.uuid4(), project_id=project_id, key=f.key, **values)
                query = query.on_conflict_do_update(index_elements=["project_id", "key"], set_=values)
                changed[db.execute(query.returning(Issue.id)).scalar_one()] = f"{f.title}\n{f.body}"
            else:
                if (row.title, row.body) != (values["title"], values["body"]):
                    changed[row.id] = f"{f.title}\n{f.body}"
                for name, value in values.items():
                    setattr(row, name, value)
        try:
            knowledge.index_issues(project_id, changed)
        except Exception:
            log.exception("could not index issues")
            db.rollback()  # so that the next time finds them changed again
            tracker = db.get_one(Tracker, project_id)
            error = "The knowledge base is not available, so the issues were not copied. Try again."
        tracker.status, tracker.error = (JobStatus.failed if error else JobStatus.ready), error
        if error is None:
            tracker.synced_at = now()
        db.commit()
        return f"{trackers.NAMES[tracker.kind]} was not searched for duplicates. {error}" if error else None


# --- What an investigation found --------------------------------------------------------------------------


def known_bugs(db: Session, project_id: uuid.UUID) -> dict[str, Bug]:
    """Bugs by the signature of their failures. The newest wins."""
    query = select(Bug).where(Bug.project_id == project_id).order_by(Bug.number)
    return {s: b for b in db.scalars(query) for s in b.signatures}


def lock_project(db: Session, project_id: uuid.UUID) -> int:
    """The next bug number. Nobody else can take it until the transaction ends."""
    db.execute(select(Project.id).where(Project.id == project_id).with_for_update())
    return (db.scalar(select(func.max(Bug.number)).where(Bug.project_id == project_id)) or 0) + 1


def environment_of(run: TestRun, failure: evidence.Failure) -> str:
    address = run.api_url if failure.script.type == "api" else run.app_url
    lines = [f"Address: {address}"]
    if failure.script.type == "browser":
        size = next((x for x in failure.script.lines if x.startswith("size ")), 'size "1280x800"')  # type: ignore[union-attr]
        lines.append(f"Browser: Chromium, window {size[6:-1]}")
    lines.append(f"Seen in: test run {run.number}, {run.created_at:%d %B %Y}")
    return "\n".join(lines)


def seen_again(bug: Bug, run: TestRun) -> str:
    """Count a known bug's new failure once per run. Returns how it stands."""
    returned = bug.status == BugStatus.fixed and (bug.last_run_number or 0) < run.number
    if (bug.last_run_number or 0) < run.number:
        bug.occurrences += 1
        bug.last_run_id, bug.last_run_number = run.id, run.number
    if returned:
        bug.status, bug.closed_at = BugStatus.confirmed, None
        return "returned"
    return "rejected" if bug.status == BugStatus.rejected else "open"


def save(
    db: Session,
    run: TestRun,
    engine: str,
    groups: list[tuple[str, list[evidence.Failure]]],
    state: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[Bug]]:
    """Store the new reports. Returns the problems for the run's page, and the bugs."""
    number = lock_project(db, run.project_id)
    problems = []
    for (_, failures), f in zip(groups, state["findings"], strict=True):
        tests = [{"id": x.id, "number": x.number, "title": x.title} for x in failures]
        problems.append(f | {"tests": tests, "bug_id": None, "bug_number": None, "known": None})
    bugs = []
    for d, matches in zip(state["drafts"], state["matches"], strict=True):
        draft = Draft(**d)
        covered = [n - 1 for n in draft.failures]
        failures = [x for n in covered for x in groups[n][1]]
        finding = Finding(**state["findings"][covered[0]])
        bug = Bug(
            id=uuid.uuid4(),
            project_id=run.project_id,
            number=number + len(bugs),
            status=BugStatus.draft,
            **draft.model_dump(exclude={"failures"}),
            environment=environment_of(run, failures[0]),
            logs=evidence.logs(failures[0]),
            root_cause=finding.root_cause,
            confidence=finding.confidence,
            suggested_fix=finding.suggested_fix,
            tests=[x.name for x in failures],
            signatures=[groups[n][0] for n in covered],
            occurrences=1,
            last_run_id=run.id,
            last_run_number=run.number,
            matches=matches,
            engine=engine,
        )
        source = next((x for x in failures if x.files), None)
        bug.files = []
        for name in source.files if source else []:
            try:
                storage.put(bug.folder + name, storage.get(f"{run.folder}{source.id}/{name}"))
            except storage.NotFound:
                continue
            bug.files = [*bug.files, name]
        db.add(bug)
        bugs.append(bug)
        for n in covered:
            problems[n] |= {"bug_id": str(bug.id), "bug_number": bug.number}
    return problems, bugs


def known_problem(bug: Bug, failures: list[evidence.Failure], standing: str) -> dict[str, Any]:
    return {
        "verdict": Verdict.defect,
        "title": bug.title,
        "root_cause": bug.root_cause,
        "confidence": bug.confidence,
        "evidence": [],
        "suggested_fix": bug.suggested_fix,
        "tests": [{"id": x.id, "number": x.number, "title": x.title} for x in failures],
        "bug_id": str(bug.id),
        "bug_number": bug.number,
        "known": standing,
    }


# --- Writing it out ---------------------------------------------------------------------------------------


def sections(bug: Bug) -> list[trackers.Section]:
    levels = f"Severity: {bug.severity}\nPriority: {bug.priority}"
    result: list[trackers.Section] = [("Importance", "text", levels)]
    if bug.environment:
        result.append(("Environment", "text", bug.environment))
    if bug.steps:
        result.append(("Steps to reproduce", "list", bug.steps))
    for heading, text in (("Expected result", bug.expected), ("Actual result", bug.actual)):
        if text:
            result.append((heading, "text", text))
    if bug.root_cause:
        sure = f" (an estimate, {bug.confidence}% sure)" if bug.confidence is not None else ""
        result.append((f"Probable cause{sure}", "text", bug.root_cause))
    if bug.suggested_fix:
        result.append(("Suggested fix", "text", bug.suggested_fix))
    if bug.logs:
        result.append(("Logs", "code", bug.logs))
    if bug.tests:
        result.append(("Found by", "text", "\n".join(bug.tests)))
    return result


def to_markdown(bug: Bug) -> str:
    return f"# {bug.title}\n\n{trackers.to_markdown(sections(bug))}"
