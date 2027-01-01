"""Is this good enough to release? The numbers behind the dashboard, and the bar that pipelines have to pass."""

import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.models import (
    Agent,
    Analysis,
    Bug,
    BugStatus,
    Change,
    Feedback,
    JobStatus,
    Outcome,
    ReleaseGate,
    RunStatus,
    TestCase,
    TestResult,
    TestRun,
    now,
)
from app.testing import runs

SEVERITIES = ["low", "medium", "high", "critical"]
OPEN = [BugStatus.draft, BugStatus.confirmed]
WEEKS = 12
_FINISHED = [Outcome.passed, Outcome.failed, Outcome.blocked]
_ACTIVE = [JobStatus.queued, JobStatus.running]


def gate_of(db: Session, project_id: uuid.UUID) -> ReleaseGate:
    return db.get(ReleaseGate, project_id) or ReleaseGate(
        project_id=project_id, pass_rate=100, severity="high"
    )


def pass_rate(counts: dict[Outcome, int]) -> int | None:
    """Percent of the tests that ran. Rounded down, so that 99.9 isn't shown as everything."""
    total = sum(counts.get(o, 0) for o in _FINISHED)
    return 100 * counts.get(Outcome.passed, 0) // total if total else None


def judge_run(run: TestRun, counts: dict[Outcome, int], gate: ReleaseGate) -> tuple[bool, str]:
    """Whether a pipeline may carry on after this run, and why."""
    if run.status != RunStatus.done:
        return False, "The run did not finish."
    rate = pass_rate(counts)
    if rate is None:
        return False, "No test ran."
    if rate < gate.pass_rate:
        return False, f"{rate}% of the tests passed, and this project asks for {gate.pass_rate}%."
    return True, f"{rate}% of the tests passed."


# --- Dashboard --------------------------------------------------------------------------------------------


def dashboard(db: Session, project_id: uuid.UUID) -> dict[str, Any]:
    latest = _latest_results(db, project_id)
    change = db.execute(
        select(Change.id, Change.number, Change.title, Change.created_at, Analysis.result)
        .join(Analysis, Analysis.change_id == Change.id)
        .where(Change.project_id == project_id, Analysis.status == JobStatus.ready)
        .order_by(Change.number.desc(), Analysis.created_at.desc())
        .limit(1)
    ).first()
    gate = gate_of(db, project_id)
    bugs = list(
        db.execute(
            select(Bug.status, Bug.severity, Bug.created_at, Bug.closed_at, Bug.confidence, Bug.engine).where(
                Bug.project_id == project_id
            )
        )
    )
    checks = _checks(db, project_id, gate, latest, change, bugs)
    states = {c["state"] for c in checks}
    sure = [b.confidence for b in bugs if b.confidence is not None]
    return {
        "verdict": "not_ready" if "failed" in states else "unknown" if "unknown" in states else "ready",
        "checks": checks,
        "gate": {"pass_rate": gate.pass_rate, "severity": gate.severity},
        "agents_active": db.scalar(
            select(func.count())
            .select_from(Analysis)
            .where(Analysis.project_id == project_id, Analysis.status.in_(_ACTIVE))
        ),
        "runs_active": db.scalar(
            select(func.count())
            .select_from(TestRun)
            .where(
                TestRun.project_id == project_id, TestRun.status.in_([RunStatus.queued, RunStatus.running])
            )
        ),
        "coverage": _coverage(db, project_id),
        "accessibility": _accessibility(db, project_id),
        "confidence": round(sum(sure) / len(sure)) if sure else None,
        "open_bugs": sum(b.status in OPEN for b in bugs),
        "change": {
            "id": change.id,
            "number": change.number,
            "title": change.title,
            "risk": change.result["risk"]["score"],
            "level": change.result["risk"]["level"],
            "chosen": sum(t["level"] != "optional" for t in change.result["tests"]),
            "tests": len(change.result["tests"]),
        }
        if change
        else None,
        "runs": _runs(db, project_id),
        "defects": _defects(bugs),
        "failures": [
            {k: getattr(r, k) for k in ("run_id", "run_number", "number", "title", "message", "outcome")}
            for r in sorted(latest, key=lambda r: (-r.run_number, r.number))
            if r.outcome != Outcome.passed
        ][:5],
        "unstable": _unstable(db, project_id),
        "agreement": _agreement(db, project_id, bugs),
    }


def _latest_results(db: Session, project_id: uuid.UUID) -> list[Any]:
    """The last result of every test that still exists."""
    query = (
        select(
            TestResult.test_case_id,
            TestResult.run_id,
            TestRun.number.label("run_number"),
            TestRun.created_at,
            TestResult.number,
            TestResult.title,
            TestResult.message,
            TestResult.outcome,
        )
        .join(TestRun, TestRun.id == TestResult.run_id)
        .where(TestRun.project_id == project_id, TestResult.outcome.in_(_FINISHED))
        .where(TestResult.test_case_id.is_not(None))
        .ext(distinct_on(TestResult.test_case_id))
        .order_by(TestResult.test_case_id, TestRun.number.desc())
    )
    return list(db.execute(query))


def _checks(db, project_id, gate, latest, change, bugs) -> list[dict[str, str]]:
    def check(title: str, state: str, detail: str) -> dict[str, str]:
        return {"title": title, "state": state, "detail": detail}

    automated = db.scalar(
        select(func.count())
        .select_from(TestCase)
        .where(TestCase.project_id == project_id, TestCase.script.is_not(None))
    )
    result = []
    title = f"At least {gate.pass_rate}% of the tests pass"
    counts = {o: sum(r.outcome == o for r in latest) for o in _FINISHED}
    rate = pass_rate(counts)
    if rate is None:
        result.append(check(title, "unknown", "No test has run yet."))
    else:
        state = "passed" if rate >= gate.pass_rate else "failed"
        detail = f"{counts[Outcome.passed]} of {len(latest)} passed the last time they ran."
        result.append(check(title, state, detail))
        if missing := max(automated - len(latest), 0):
            result.append(check("Every automated test has run", "unknown", f"{missing} never ran."))
        else:
            result.append(check("Every automated test has run", "passed", f"All {automated} did."))

    blocking = SEVERITIES[SEVERITIES.index(gate.severity) :]
    count = sum(b.status in OPEN and b.severity in blocking for b in bugs)
    worst = "critical" if gate.severity == "critical" else f"{gate.severity} or worse"
    result.append(
        check(
            f"No open bug that is {worst}",
            "failed" if count else "passed",
            f"{count} open, drafts included." if count else "None is open.",
        )
    )
    if change:
        must = {t["id"]: t for t in change.result["tests"] if t["level"] == "must" and t["type"] != "manual"}
        since = {str(r.test_case_id): r.outcome for r in latest if r.created_at >= change.created_at}
        title = f"Tests for change {change.number} pass"
        failed = sum(since.get(i, Outcome.passed) != Outcome.passed for i in must)
        waiting = sum(i not in since for i in must)
        if not must:
            result.append(check(title, "unknown", "No automated test is clearly about it."))
        elif failed:
            result.append(check(title, "failed", f"{failed} of {len(must)} failed or were blocked."))
        elif waiting:
            result.append(check(title, "unknown", f"{waiting} of {len(must)} haven't run since."))
        else:
            result.append(check(title, "passed", f"All {len(must)} did."))
    return result


def _coverage(db: Session, project_id: uuid.UUID) -> dict[str, int] | None:
    """Requirements that at least one test refers to, in the documents that were analyzed."""
    analyses = (
        select(Analysis.document_id, Analysis.result)
        .where(Analysis.project_id == project_id, Analysis.agent == Agent.requirements)
        .where(Analysis.status == JobStatus.ready)
        .ext(distinct_on(Analysis.document_id))
        .order_by(Analysis.document_id, Analysis.created_at.desc())
    )
    wanted = {
        (document_id, i["id"])
        for document_id, result in db.execute(analyses)
        for i in result["items"]
        if i["section"] == "requirements"
    }
    if not wanted:
        return None
    tests = select(TestCase.document_id, TestCase.refs).where(TestCase.project_id == project_id)
    covered = {(document_id, ref) for document_id, refs in db.execute(tests) for ref in refs}
    return {"covered": len(wanted & covered), "total": len(wanted)}


def _accessibility(db: Session, project_id: uuid.UUID) -> int | None:
    """The average over the latest review of every design."""
    query = (
        select(Analysis.result["score"]["categories"])
        .where(Analysis.project_id == project_id, Analysis.agent == Agent.design_review)
        .where(Analysis.status == JobStatus.ready)
        .ext(distinct_on(Analysis.design_id))
        .order_by(Analysis.design_id, Analysis.created_at.desc())
    )
    scores = [
        c["score"]
        for categories in db.scalars(query)
        for c in categories
        if c["section"] == "accessibility" and c["score"] is not None
    ]
    return round(sum(scores) / len(scores)) if scores else None


def _runs(db: Session, project_id: uuid.UUID) -> list[dict[str, Any]]:
    """The last runs, oldest first."""
    found = db.scalars(
        select(TestRun)
        .where(TestRun.project_id == project_id, TestRun.status == RunStatus.done)
        .order_by(TestRun.number.desc())
        .limit(15)
    ).all()
    counts = runs.counts(db, [r.id for r in found])
    return [
        {"id": r.id, "number": r.number, "created_at": r.created_at}
        | {o.value: counts[r.id].get(o, 0) for o in _FINISHED}
        for r in reversed(found)
    ]


def _defects(bugs: list[Any]) -> list[dict[str, Any]]:
    """Per week, how many bugs were found and closed, and how many were open at its end."""
    today = now()
    monday = (today - timedelta(days=today.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    weeks = []
    for back in range(WEEKS - 1, -1, -1):
        start = monday - timedelta(weeks=back)
        end = start + timedelta(weeks=1)

        def within(moment: datetime | None, start=start, end=end) -> bool:
            return moment is not None and start <= moment < end

        weeks.append(
            {
                "week": start.date(),
                "found": sum(within(b.created_at) for b in bugs),
                "closed": sum(within(b.closed_at) for b in bugs),
                "open": sum(b.created_at < end and (b.closed_at is None or b.closed_at >= end) for b in bugs),
            }
        )
    return weeks


def _unstable(db: Session, project_id: uuid.UUID) -> list[dict[str, Any]]:
    """Tests that changed between passing and failing at least twice in their last ten runs."""
    ids = select(TestRun.id).where(TestRun.project_id == project_id).order_by(TestRun.number.desc()).limit(10)
    history: dict[uuid.UUID, list[bool]] = defaultdict(list)
    names: dict[uuid.UUID, tuple[int, str]] = {}
    for r in db.execute(
        select(TestResult.test_case_id, TestResult.number, TestResult.title, TestResult.outcome, TestResult.attempts)
        .join(TestRun, TestRun.id == TestResult.run_id)
        .where(TestResult.run_id.in_(ids), TestResult.test_case_id.is_not(None))
        .where(TestResult.outcome.in_([Outcome.passed, Outcome.failed]))
        .order_by(TestRun.number.desc())
    ):  # fmt: skip
        if r.outcome == Outcome.passed and r.attempts > 1:
            history[r.test_case_id] += [True, False]  # it did both in one run
        history[r.test_case_id].append(r.outcome == Outcome.passed)
        names.setdefault(r.test_case_id, (r.number, r.title))
    found = []
    for case_id, passed in history.items():
        turns = sum(a != b for a, b in zip(passed, passed[1:], strict=False))
        if turns >= 2:
            found.append({"number": names[case_id][0], "title": names[case_id][1], "turns": turns})
    return sorted(found, key=lambda f: -f["turns"])[:5]


def _agreement(db: Session, project_id: uuid.UUID, bugs: list[Any]) -> list[dict[str, Any]]:
    """How often people agreed with the agents."""
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for agent, right, count in db.execute(
        select(Feedback.agent, Feedback.right, func.count())
        .where(Feedback.project_id == project_id, Feedback.right.is_not(None))
        .group_by(Feedback.agent, Feedback.right)
    ):
        counts[agent][0 if right else 1] = count
    written = [b for b in bugs if b.engine]
    right = sum(b.status in (BugStatus.confirmed, BugStatus.fixed) for b in written)
    wrong = sum(b.status == BugStatus.rejected for b in written)
    if right or wrong:
        counts["bug_reports"] = [right, wrong]
    return [{"agent": agent, "right": r, "wrong": w} for agent, (r, w) in sorted(counts.items())]
