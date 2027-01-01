"""Changes to the code: reading them from GitHub, and what earlier runs say about the tests they may break."""

import logging
import re
import uuid
from collections import defaultdict
from urllib.parse import unquote, urlsplit

import httpx2
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.regression import diff
from app.agents.regression.schema import Candidate
from app.errors import PermanentError
from app.models import (
    Agent,
    Analysis,
    Bug,
    BugStatus,
    Change,
    Outcome,
    Project,
    TestCase,
    TestResult,
    TestRun,
    Tracker,
    TrackerKind,
)
from app.security import decrypt

log = logging.getLogger(__name__)

GITHUB_API = "https://api.github.com"
FINISHED = [Outcome.passed, Outcome.failed, Outcome.blocked]
_HISTORY = 50  # runs


def add(
    db: Session,
    project_id: uuid.UUID,
    engine: str,
    title: str,
    text: str,
    url: str | None = None,
    user_id: uuid.UUID | None = None,
    pipeline: str | None = None,
) -> tuple[Change, Analysis]:
    """Store a change with the analysis that will plan its tests. The caller commits and queues it."""
    if len(text) > diff.MAX_CHARS:
        raise PermanentError("This change is too large. Plan it in smaller parts, or run every test.")
    text = text.replace("\0", "")
    files = diff.parse(text)
    db.execute(select(Project.id).where(Project.id == project_id).with_for_update())  # for the number
    last = db.scalar(select(func.max(Change.number)).where(Change.project_id == project_id)) or 0
    change = Change(
        id=uuid.uuid4(),
        project_id=project_id,
        number=last + 1,
        title=title.strip()[:300] or f"Change {last + 1}",
        url=url,
        diff=diff.without_secrets(text, files),
        files=[f.summary() for f in files],
        created_by=user_id,
        pipeline=pipeline,
    )
    db.add(change)
    db.flush()
    analysis = Analysis(
        project_id=project_id, change_id=change.id, agent=Agent.regression, engine=engine, created_by=user_id
    )
    db.add(analysis)
    return change, analysis


# --- GitHub -----------------------------------------------------------------------------------------------


def from_github(address: str, tracker: Tracker | None) -> tuple[str, str, str]:
    """Title, diff and address of a pull request, a commit or a comparison."""
    parts = urlsplit(address.strip())
    folders = [unquote(p) for p in parts.path.split("/") if p]
    if parts.scheme != "https" or parts.hostname != "github.com" or len(folders) < 4:
        raise PermanentError(
            "Give the address of a pull request, commit or comparison on github.com. For other places, paste the diff."
        )
    owner, name, kind, what = folders[0], folders[1], folders[2], "/".join(folders[3:])
    repository = f"{owner}/{name}"
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repository) or ".." in what.split("/"):
        raise PermanentError("This isn't the address of a repository on GitHub.")
    if kind == "pull" and folders[3].isdigit():
        path = f"pulls/{folders[3]}"
    elif kind == "commit" and re.fullmatch(r"[0-9a-f]{7,64}", folders[3]):
        path = f"commits/{folders[3]}"
    elif kind == "compare" and re.fullmatch(r"[\w./-]+\.\.\.[\w./-]+", what):
        path = f"compare/{what}"
    else:
        raise PermanentError("Open the pull request, commit or comparison on GitHub, and copy its address.")
    headers = {"User-Agent": "QAMind"}
    own = tracker is not None and tracker.kind == TrackerKind.github and tracker.site == "https://github.com"
    # The project's token goes along only for the repository it was given for.
    if own and tracker.place.lower() == repository.lower() and (token := decrypt(tracker.token)):
        headers["Authorization"] = f"Bearer {token}"
    with httpx2.Client(base_url=GITHUB_API, headers=headers, timeout=30, follow_redirects=False) as http:
        text = _get(http, f"/repos/{repository}/{path}", "application/vnd.github.diff", repository).text
        title = f"{repository} {what}"
        if kind != "compare":
            data = _get(http, f"/repos/{repository}/{path}", "application/vnd.github+json", repository).json()
            title = data["title"] if kind == "pull" else data["commit"]["message"].partition("\n")[0]
    return title, text, f"https://github.com/{repository}/{kind}/{what if kind == 'compare' else folders[3]}"


def _get(http: httpx2.Client, path: str, accept: str, repository: str) -> httpx2.Response:
    try:
        reply = http.get(path, headers={"Accept": accept})
    except httpx2.HTTPError as exc:
        log.warning("GitHub: %s", exc)
        raise PermanentError("GitHub could not be reached. Try again in a moment.") from None
    if reply.status_code in (401, 403, 404, 429):
        raise PermanentError(
            f"GitHub doesn't show this change in {repository}. If the repository is private, connect it under Bugs "
            "with a token that can also read Contents and Pull requests, or paste the diff."
        )
    if reply.status_code == 406:
        raise PermanentError("This change is too large for GitHub to show. Paste the output of `git diff`.")
    if reply.status_code != 200:
        raise PermanentError(f"GitHub answered {reply.status_code}. Try again in a moment.")
    return reply


# --- Tests and their history ------------------------------------------------------------------------------


def candidates(db: Session, project_id: uuid.UUID, change: Change) -> list[Candidate]:
    """Every test of the project, with what earlier runs say about it."""
    recent = select(TestRun.id).where(TestRun.project_id == project_id).order_by(TestRun.number.desc())
    outcomes: dict[uuid.UUID, list[str]] = defaultdict(list)
    duration: dict[uuid.UUID, int] = {}
    for case_id, outcome, ms in db.execute(
        select(TestResult.test_case_id, TestResult.outcome, TestResult.duration_ms)
        .join(TestRun, TestRun.id == TestResult.run_id)
        .where(TestResult.run_id.in_(recent.limit(_HISTORY)), TestResult.outcome.in_(FINISHED))
        .where(TestResult.test_case_id.is_not(None))
        .order_by(TestRun.number.desc())
    ):
        outcomes[case_id].append(outcome)
        if ms is not None:
            duration.setdefault(case_id, ms)
    # What ran for an earlier change and failed is the best hint of what the same files break.
    failed_with: dict[uuid.UUID, set[str]] = defaultdict(set)
    for case_id, files in db.execute(
        select(TestResult.test_case_id, Change.files)
        .join(TestRun, TestRun.id == TestResult.run_id)
        .join(Change, Change.id == TestRun.change_id)
        .where(Change.project_id == project_id, Change.id != change.id)
        .where(TestResult.outcome == Outcome.failed, TestResult.test_case_id.is_not(None))
    ):
        failed_with[case_id].update(f["path"] for f in files if f["kind"] not in {"docs", "tests"})
    open_bugs: dict[int, list[int]] = defaultdict(list)
    for number, names in db.execute(
        select(Bug.number, Bug.tests)
        .where(Bug.project_id == project_id, Bug.status.in_([BugStatus.draft, BugStatus.confirmed]))
        .order_by(Bug.number.desc())
    ):
        for name in names:
            if match := re.match(r"TC-(\d+):", name):
                open_bugs[int(match[1])].append(number)
    found = []
    for t in db.scalars(select(TestCase).where(TestCase.project_id == project_id).order_by(TestCase.number)):
        script = t.script or {}
        lines = script.get("lines") or []
        found.append(
            Candidate(
                id=str(t.id),
                number=t.number,
                title=t.title,
                category=t.category,
                priority=t.priority,
                type=script.get("type", "manual"),
                text=" ".join([*(lines or t.steps), t.expected]),
                method=script.get("method", ""),
                path=script.get("path", ""),
                changes_data=t.changes_data,
                duration_ms=duration.get(t.id),
                outcomes=outcomes[t.id],
                open_bugs=open_bugs[t.number],
                failed_with=sorted(failed_with[t.id]),
            )
        )
    return found
