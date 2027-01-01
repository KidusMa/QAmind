"""What every other agent found, read from the database as it is now.

An area that nobody looked at is reported as missing. It is never counted as good.
"""

import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app import learning, release
from app.agents.findings import ORDER, Finding, at_least, in_order
from app.agents.performance import rules as performance
from app.agents.performance.schema import Limits, PerformanceReport
from app.agents.security.schema import SecurityReport
from app.agents.sign_off.schema import AREAS, Area, Evidence, Gates, State
from app.models import (
    Agent,
    Analysis,
    Assessment,
    Bug,
    BugStatus,
    Change,
    Feedback,
    JobStatus,
    Outcome,
    ReleaseGate,
    TestCase,
    TestResult,
    TestRun,
    now,
)

_FINISHED = [Outcome.passed, Outcome.failed, Outcome.blocked]
_FUNCTIONAL = {"functional", "negative", "boundary"}
_OTHER = {"localization", "compatibility", "responsive", "visual"}
_SCANS = 30  # of each kind, from the newest


@dataclass
class Collected:
    evidence: list[Evidence]
    accepted: list[str] = field(default_factory=list)
    change: str | None = None


def many(n: int, noun: str) -> str:
    return f"{n:,} {noun}{'' if n == 1 else 's'}"


def collect(db: Session, project_id: uuid.UUID, gates: Gates) -> Collected:
    return _Collector(db, project_id, gates).run()


class _Collector:
    def __init__(self, db: Session, project_id: uuid.UUID, gates: Gates):
        self.db, self.project_id, self.gates = db, project_id, gates
        self.gate: ReleaseGate = release.gate_of(db, project_id)
        self.oldest = now() - timedelta(days=gates.max_age_days)
        self.accepted: list[str] = []

    def run(self) -> Collected:
        self.change = self.db.execute(
            select(Change.id, Change.number, Change.title, Change.created_at)
            .where(Change.project_id == self.project_id)
            .order_by(Change.number.desc())
            .limit(1)
        ).first()
        self.cases = self.db.execute(
            select(
                TestCase.id,
                TestCase.number,
                TestCase.title,
                TestCase.category,
                TestCase.actual,
                TestCase.script["type"].astext.label("type"),
            ).where(TestCase.project_id == self.project_id)
        ).all()
        self.results = self._latest_results()
        self.wrong = set(
            self.db.scalars(
                select(Feedback.about)
                .where(Feedback.project_id == self.project_id, Feedback.right.is_(False))
                .where(Feedback.agent.in_([Agent.performance, Agent.security]))
            )
        )
        rejected = select(Bug.signatures).where(
            Bug.project_id == self.project_id, Bug.status == BugStatus.rejected
        )
        self.rejected = {s for found in self.db.scalars(rejected) for s in found}
        evidence = [
            self._tests("functional", lambda c: c.category in _FUNCTIONAL and c.type is not None),
            self._tests("api", lambda c: c.type == "api"),
            self._tests("ui", lambda c: c.type == "browser"),
            self._regression(),
            self._performance(),
            self._security(),
            self._accessibility(),
            self._coverage(),
            self._bugs(),
            self._manual(),
            self._other(),
        ]
        name = f"Change {self.change.number}: {self.change.title}" if self.change else None
        return Collected(evidence, list(dict.fromkeys(self.accepted)), name)

    # --- Helpers ---

    def _latest_results(self) -> dict[uuid.UUID, Any]:
        """The last result of every test that still exists."""
        query = (
            select(
                TestResult.test_case_id,
                TestResult.outcome,
                TestResult.run_id,
                TestRun.number.label("run_number"),
                TestRun.created_at,
            )
            .join(TestRun, TestRun.id == TestResult.run_id)
            .where(TestRun.project_id == self.project_id, TestResult.outcome.in_(_FINISHED))
            .where(TestResult.test_case_id.is_not(None))
            .ext(distinct_on(TestResult.test_case_id))
            .order_by(TestResult.test_case_id, TestRun.number.desc())
        )
        return {r.test_case_id: r for r in self.db.execute(query)}

    def _make(self, area: Area, state: State, detail: str, **rest: Any) -> Evidence:
        return Evidence(area=area, title=AREAS[area], state=state, detail=detail, **rest)

    def _old(self, moment: datetime) -> str | None:
        """Why evidence from then no longer says enough about what will be released."""
        if self.change and moment < self.change.created_at:
            return f"It is from before change {self.change.number}."
        if moment < self.oldest:
            return f"It is older than {many(self.gates.max_age_days, 'day')}."
        return None

    def _reports(self, agent: Agent) -> list[tuple[Assessment, Analysis]]:
        query = (
            select(Assessment, Analysis)
            .join(Analysis, Analysis.assessment_id == Assessment.id)
            .where(Assessment.project_id == self.project_id, Assessment.agent == agent)
            .where(Analysis.status == JobStatus.ready)
            .order_by(Assessment.number.desc())
            .limit(_SCANS)
        )
        return [(a, b) for a, b in self.db.execute(query)]

    def _counting(self, findings: list[Finding]) -> list[Finding]:
        """Without those that a person called wrong, here or as a bug."""
        kept = []
        for f in findings:
            if learning.about(f.subject) in self.wrong or f"finding:{f.key}" in self.rejected:
                self.accepted.append(f.subject)
            else:
                kept.append(f)
        return kept

    # --- Areas ---

    def _tests(self, area: Area, belongs) -> Evidence:
        cases = [c for c in self.cases if belongs(c)]
        if not cases:
            return self._make(
                area, "missing", "The project has no such test that runs by itself.", link="/tests",
                action="Generate or write tests of this kind, and run them.",
            )  # fmt: skip
        ran = [(c, self.results[c.id]) for c in cases if c.id in self.results]
        if not ran:
            return self._make(
                area, "missing", f"None of the {many(len(cases), 'test')} has run.", link="/tests",
                action="Run these tests.",
            )  # fmt: skip
        counts = Counter(Outcome(r.outcome) for _, r in ran)
        rate = release.pass_rate(counts) or 0
        last = max((r for _, r in ran), key=lambda r: r.run_number)
        bad = sorted((c for c, r in ran if r.outcome != Outcome.passed), key=lambda c: c.number)
        never = len(cases) - len(ran)
        old = sum(self._old(r.created_at) is not None for _, r in ran)
        facts = [f"{many(counts[o], 'test')} {o.value}" for o in _FINISHED if counts[o]]
        state: State = "passed"
        detail, action = f"{rate}% passed, and this project asks for {self.gate.pass_rate}%.", ""
        if rate < self.gate.pass_rate:
            state, action = "failed", "Fix what fails, or correct the tests, and run them again."
        elif never or old:
            state = "warning"
            if never:
                detail += f" {many(never, 'test')} never ran."
            if old:
                detail += f" {many(old, 'result')} {'is' if old == 1 else 'are'} out of date."
            action = "Run the tests that never ran or have old results."
        return self._make(
            area, state, detail, facts=facts, action=action, link=f"/runs/{last.run_id}",
            problems=[f"TC-{c.number}: {c.title}" for c in bad[:5]], at=last.created_at.isoformat(),
            agents=["Test runner"],
        )  # fmt: skip

    def _regression(self) -> Evidence:
        if self.change is None:
            return self._make(
                "regression", "missing", "No change was added, so nobody knows which tests are about it.",
                action="Add the change under Regression, and run the tests that QAMind chooses.", link="/changes",
                blocks_when_missing=False,
            )  # fmt: skip
        link = f"/changes/{self.change.id}"
        plan = self.db.scalar(
            select(Analysis.result)
            .where(Analysis.change_id == self.change.id, Analysis.status == JobStatus.ready)
            .order_by(Analysis.created_at.desc())
            .limit(1)
        )
        name = f"Change {self.change.number}"
        if plan is None:
            return self._make(
                "regression", "missing", f"{name} has no plan.", link=link, action="Plan its tests again."
            )
        risk = f"Risk {plan['risk']['score']} of 100"
        must = {t["id"]: t for t in plan["tests"] if t["level"] == "must" and t["type"] != "manual"}
        if not must:
            return self._make(
                "regression", "warning", f"No automated test is clearly about {name.lower()}.", facts=[risk],
                link=link, action="Add a test for what changed.", agents=["Regression planning"],
            )  # fmt: skip
        since = {str(i): r.outcome for i, r in self.results.items() if r.created_at >= self.change.created_at}
        failed = [t for i, t in must.items() if since.get(i, Outcome.passed) != Outcome.passed]
        waiting = [t for i, t in must.items() if i not in since]
        state: State = (
            "failed"
            if failed
            else "missing"
            if len(waiting) == len(must)
            else "warning"
            if waiting
            else "passed"
        )
        passed = len(must) - len(failed) - len(waiting)
        detail = f"{passed} of the {many(len(must), 'test')} that must run for {name.lower()} passed."
        if waiting:
            detail += f" {len(waiting)} haven't run since it was added."
        return self._make(
            "regression", state, detail, facts=[risk], link=link, agents=["Regression planning", "Test runner"],
            problems=[f"TC-{t['number']}: {t['title']}" for t in failed[:5]],
            action={"failed": "Fix what fails, and run them again.", "passed": ""}.get(state, "Run the tests that must run."),
        )  # fmt: skip

    def _failing(self, category: str) -> list[str]:
        return [
            f"TC-{c.number}: {c.title}"
            for c in sorted(self.cases, key=lambda c: c.number)
            if c.category == category
            and c.id in self.results
            and self.results[c.id].outcome == Outcome.failed
        ]

    def _performance(self) -> Evidence:
        failing = self._failing("performance")
        latest: dict[str, tuple[Assessment, PerformanceReport]] = {}
        for assessment, analysis in self._reports(Agent.performance):
            latest.setdefault(
                assessment.settings["kind"], (assessment, PerformanceReport(**(analysis.result or {})))
            )
        main = latest.get("load") or latest.get("endurance")
        if main is None:
            others = ", ".join(performance.NAMES[k].lower() for k in latest)
            detail = "No load test has finished." + (f" There is only a {others}." if others else "")
            return self._make(
                "performance", "failed" if failing else "missing", detail, link="/performance",
                problems=failing[:5], action="Run a load test with the number of users that you expect.",
            )  # fmt: skip
        assessment, report = main
        stage = report.measured.stages[report.main]
        # The gates of today, which can be stricter than at the time of the test.
        limits = Limits(p95_ms=self.gates.p95_ms, error_rate=self.gates.error_rate)
        within = performance.within(stage, limits) and stage.users >= assessment.settings["users"]
        old = self._old(assessment.created_at)
        severe: list[str] = []
        for kind, (_, r) in latest.items():
            for f in self._counting(r.findings):
                # The limits are judged above, and a stress test goes beyond them on purpose.
                if (
                    at_least(f.severity, "high")
                    and f.category in ("stability", "resources")
                    and kind != "stress"
                ):
                    severe.append(f"{performance.NAMES[kind]}: {f.subject}")
        facts = [f"Load test with {many(stage.users, 'user')}, {stage.rps:g} requests a second"]
        for kind in ("scalability", "stress"):
            if kind in latest and (capacity := latest[kind][1].capacity):
                facts.append(
                    f"{performance.NAMES[kind]}: within the limits up to {many(capacity['users'], 'user')}"
                )
        never = [performance.NAMES[k].lower() for k in ("stress", "endurance") if k not in latest]
        if never:
            facts.append(f"Never done: {' and '.join(never)}")
        detail = (
            f"95% of the answers within {performance.ms(stage.stats.p95)} (limit {performance.ms(limits.p95_ms)}), "
            f"{stage.stats.error_rate:g}% errors (limit {limits.error_rate:g}%)."
        )
        state: State = "failed" if not within else "warning" if old or severe or failing else "passed"
        action = "Work through the findings of the load test, and repeat it." if not within or severe else ""
        if old:
            detail += f" {old}"
            action = action or "Repeat the load test."
        if failing and not action:
            action = "Look at the performance tests that fail."
        return self._make(
            "performance", state, detail, facts=facts, problems=[*severe, *failing][:5], action=action,
            link=f"/performance/{assessment.id}", at=assessment.created_at.isoformat(),
            agents=["Performance testing"],
        )  # fmt: skip

    def _security(self) -> Evidence:
        failing = self._failing("security")
        scans = [(a, SecurityReport(**(b.result or {}))) for a, b in self._reports(Agent.security)]
        findings: list[Finding] = []
        looked: dict[str, datetime] = {}
        # A scan of a change adds to the last scan of all the code, and a new full scan replaces both.
        for part in ("secrets", "packages", "code", "probe"):
            for assessment, report in scans:
                if part not in report.parts:
                    continue
                findings += [f for f in report.findings if f.part == part]
                if part == "probe" or not report.partial:
                    looked[part] = assessment.created_at
                    break
        if not scans:
            return self._make(
                "security", "failed" if failing else "missing", "No security scan has finished.",
                link="/security", problems=failing[:5],
                action="Scan the running application and its code.",
            )  # fmt: skip
        newest = scans[0][0]
        open_ = in_order(self._counting(findings))
        serious = [f for f in open_ if at_least(f.severity, self.gates.security_severity)]
        counts = Counter(f.severity for f in open_)
        names = {
            "secrets": "passwords in the code",
            "packages": "known vulnerabilities of packages",
            "code": "the code",
            "probe": "the running application",
        }
        gaps = [names[p] for p in names if p not in looked]
        old = [names[p] for p, moment in looked.items() if self._old(moment)]
        found = ", ".join(f"{counts[s]} {s}" for s in ORDER[:4] if counts[s])
        detail = f"Open findings: {found}." if found else "There are no open findings."
        state: State = "passed"
        action = ""
        if serious or failing:
            state = "failed"
            action = "Fix these, or mark them as wrong with a reason, and scan again."
        elif gaps or old:
            state = "warning"
            action = "Scan what is missing or out of date."
        if gaps:
            detail += f" Not looked at: {', '.join(gaps)}."
        if old:
            detail += f" Out of date: {', '.join(old)}."
        return self._make(
            "security", state, detail, problems=[*(f.subject for f in serious), *failing][:5], action=action,
            facts=[f"{len(looked)} of {len(names)} parts were looked at"], link=f"/security/{newest.id}",
            at=newest.created_at.isoformat(), agents=["Security testing"],
        )  # fmt: skip

    def _accessibility(self) -> Evidence:
        """Designs are measured. The built application is only checked where a test exists for it."""
        reviews = self.db.execute(
            select(Analysis.design_id, Analysis.created_at)
            .where(Analysis.project_id == self.project_id, Analysis.agent == Agent.design_review)
            .where(Analysis.status == JobStatus.ready)
            .order_by(Analysis.created_at.desc())
        ).all()
        score = release._accessibility(self.db, self.project_id)
        cases = [c for c in self.cases if c.category == "accessibility"]
        ran = [c for c in cases if c.id in self.results]
        failing = self._failing("accessibility")
        if score is None and not ran:
            hint = f" {many(len(cases), 'accessibility test')} never ran." if cases else ""
            return self._make(
                "accessibility", "missing", f"No design was reviewed and no accessibility test ran.{hint}",
                link="/designs", action="Review a design, and check the pages with a keyboard and a screen reader.",
            )  # fmt: skip
        facts = [f"{len(ran)} of {many(len(cases), 'accessibility test')} ran"]
        if score is None:
            detail = "Only tests looked at it. No design was reviewed."
        else:
            detail = (
                f"The designs score {score} of 100, and this project asks for {self.gates.accessibility}."
            )
        state: State = "warning"
        action = "Check the built pages with a keyboard and a screen reader."
        if (score is not None and score < self.gates.accessibility) or failing:
            state, action = (
                "failed",
                "Fix the accessibility findings of the design review, and review it again.",
            )
        elif ran and score is not None:
            state, action = "passed", ""
        elif score is not None:
            detail += " That is about the designs, and nobody checked the built application."
        return self._make(
            "accessibility", state, detail, facts=facts, problems=failing[:5], action=action, link="/designs",
            at=reviews[0].created_at.isoformat() if reviews else None, agents=["Design review"],
        )  # fmt: skip

    def _coverage(self) -> Evidence:
        found = release._coverage(self.db, self.project_id)
        if not found:
            return self._make(
                "coverage", "missing", "No requirements document was analyzed.", link="",
                action="Analyze the requirements, and generate tests from them.",
            )  # fmt: skip
        share = 100 * found["covered"] // found["total"]
        enough = share >= self.gates.coverage
        return self._make(
            "coverage", "passed" if enough else "failed",
            f"{found['covered']} of {many(found['total'], 'requirement')} have a test, which is {share}%. This project "
            f"asks for {self.gates.coverage}%.",
            link="/tests", action="" if enough else "Write tests for the other requirements.",
            agents=["Requirement analysis", "Test cases"],
        )  # fmt: skip

    def _bugs(self) -> Evidence:
        query = select(Bug.number, Bug.title, Bug.severity).where(
            Bug.project_id == self.project_id, Bug.status.in_(release.OPEN)
        )
        found = self.db.execute(query).all()
        bar = release.SEVERITIES.index(self.gate.severity)
        blocking = [b for b in found if release.SEVERITIES.index(b.severity) >= bar]
        blocking.sort(key=lambda b: (-release.SEVERITIES.index(b.severity), b.number))
        counts = Counter(b.severity for b in found)
        listed = ", ".join(f"{counts[s]} {s}" for s in reversed(release.SEVERITIES) if counts[s])
        # Without a single test, "no bugs" only means that nobody looked.
        if not found and not self.results:
            return self._make(
                "bugs", "warning", "No bug is open, but no test has run either.", link="/bugs",
                action="Run the tests first.",
            )  # fmt: skip
        return self._make(
            "bugs", "failed" if blocking else "passed",
            f"{listed}. Drafts are included." if found else "None is open.",
            problems=[f"BUG-{b.number}: {b.title}" for b in blocking[:5]], link="/bugs",
            action="Fix or reject them." if blocking else "", agents=["Bug reports"],
        )  # fmt: skip

    def _manual(self) -> Evidence:
        cases = [c for c in self.cases if c.type is None]
        if not cases:
            return self._make(
                "manual", "missing", "The project has no test for a person to carry out.", link="/tests",
                action="Decide whether someone should try the main tasks by hand.",
            )  # fmt: skip
        done = [c for c in cases if c.actual.strip()]
        state: State = "missing" if not done else "warning"
        detail = f"{len(done)} of {many(len(cases), 'test')} by hand have an actual result."
        if done:
            detail += " QAMind doesn't know whether it is the expected one, so a person has to read them."
        return self._make(
            "manual", state, detail, link="/tests", action="Carry them out, and compare the actual results.",
            agents=["Testers"] if done else [],
        )  # fmt: skip

    def _other(self) -> Evidence:
        cases = [c for c in self.cases if c.category in _OTHER]
        ran = [c for c in cases if c.id in self.results]
        bad = [c for c in ran if self.results[c.id].outcome != Outcome.passed]
        if not ran:
            return self._make(
                "other", "missing",
                f"{many(len(cases), 'test')} for these, and none ran." if cases else "No test looks at these.",
                link="/tests", action="Try the main tasks on a phone, in another browser and in every language.",
            )  # fmt: skip
        state: State = "failed" if bad else "passed" if len(ran) == len(cases) else "warning"
        return self._make(
            "other", state, f"{len(ran) - len(bad)} of {many(len(cases), 'test')} passed. Runs use Chromium only.",
            problems=[f"TC-{c.number}: {c.title}" for c in bad[:5]], link="/tests", agents=["Test runner"],
            action="" if state == "passed" else "Run the others, and look at what fails.",
        )  # fmt: skip


def stored_gates(row: Any) -> Gates:
    return Gates(**row.gates) if row else Gates()
