import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Role(StrEnum):
    viewer = "viewer"
    editor = "editor"
    owner = "owner"


class DocumentKind(StrEnum):
    requirements = "requirements"
    user_story = "user_story"
    design = "design"
    api_spec = "api_spec"
    test_cases = "test_cases"
    bug_report = "bug_report"
    release_notes = "release_notes"
    other = "other"


class JobStatus(StrEnum):
    queued = "queued"
    running = "running"
    ready = "ready"
    failed = "failed"


def now() -> datetime:
    return datetime.now(UTC)


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def timestamp() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=now)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("oidc_issuer", "oidc_subject"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str | None] = mapped_column(String(300))
    oidc_issuer: Mapped[str | None] = mapped_column(String(500))
    oidc_subject: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = timestamp()


class LoginSession(Base):
    __tablename__ = "login_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship()


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = timestamp()


class Membership(Base):
    __tablename__ = "memberships"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[Role] = mapped_column(String(20))

    user: Mapped[User] = relationship()


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("project_id", "sha256"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    kind: Mapped[DocumentKind] = mapped_column(String(30))
    file_type: Mapped[str] = mapped_column(String(10))
    size: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(200))
    text: Mapped[str | None] = mapped_column(Text, deferred=True)
    chunk_count: Mapped[int] = mapped_column(default=0)  # passages in the knowledge base
    # Only for a long document: where it is split for reading. See app/splitting.py.
    parts: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True), deferred=True)
    part_count: Mapped[int] = mapped_column(default=0)
    status: Mapped[JobStatus] = mapped_column(String(20), default=JobStatus.queued)
    error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = timestamp()


class DesignSource(StrEnum):
    figma = "figma"
    images = "images"
    file = "file"


class Design(Base):
    __tablename__ = "designs"

    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    source: Mapped[DesignSource] = mapped_column(String(20))
    figma_url: Mapped[str | None] = mapped_column(Text)
    # Each import gets its own folder, so pictures in older reviews stay as they were.
    imports: Mapped[int] = mapped_column(default=0)
    screen_count: Mapped[int] = mapped_column(default=0)
    imported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[JobStatus] = mapped_column(String(20), default=JobStatus.queued)
    error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = timestamp()

    @property
    def folder(self) -> str:
        return f"{self.project_id}/designs/{self.id}/"


class DesignSettings(Base):
    """Per project: access to Figma, and the design system that designs are compared with."""

    __tablename__ = "design_settings"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    figma_token: Mapped[str | None] = mapped_column(Text)  # encrypted, see app/security.py
    tokens: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    tokens_name: Mapped[str | None] = mapped_column(String(300))


class Agent(StrEnum):
    requirements = "requirements"
    design_review = "design_review"
    test_cases = "test_cases"
    api_tests = "api_tests"
    failures = "failures"
    regression = "regression"
    performance = "performance"
    security = "security"
    sign_off = "sign_off"
    visual = "visual"


class Analysis(Base):
    """One run of an agent, on a document, a design, a test run, a change or an assessment."""

    __tablename__ = "analyses"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(document_id, design_id, run_id, change_id, assessment_id) = 1", name="one_subject"
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    design_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("designs.id", ondelete="CASCADE"), index=True
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("test_runs.id", ondelete="CASCADE"), index=True
    )
    change_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("changes.id", ondelete="CASCADE"), index=True
    )
    assessment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), index=True
    )
    agent: Mapped[Agent] = mapped_column(String(30))
    engine: Mapped[str] = mapped_column(String(120))
    status: Mapped[JobStatus] = mapped_column(String(20), default=JobStatus.queued)
    error: Mapped[str | None] = mapped_column(Text)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = timestamp()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    document: Mapped[Document | None] = relationship()
    design: Mapped[Design | None] = relationship()
    steps: Mapped[list["AgentStep"]] = relationship(order_by="AgentStep.id")


class AgentStep(Base):
    """One node execution. This is the agent execution log shown in the interface."""

    __tablename__ = "agent_steps"

    id: Mapped[int] = mapped_column(primary_key=True)
    analysis_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(50))
    status: Mapped[JobStatus] = mapped_column(String(20))
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    started_at: Mapped[datetime] = timestamp()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TestCase(Base):
    __tablename__ = "test_cases"
    __table_args__ = (UniqueConstraint("project_id", "number"),)
    __test__ = False  # not something for pytest to collect

    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    number: Mapped[int]
    title: Mapped[str] = mapped_column(String(300))  # the test scenario
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(30))
    priority: Mapped[str] = mapped_column(String(10))
    preconditions: Mapped[list[str]] = mapped_column(JSONB, default=list)
    steps: Mapped[list[str]] = mapped_column(JSONB, default=list)
    test_data: Mapped[list[dict[str, str]]] = mapped_column(JSONB, default=list)
    expected: Mapped[str] = mapped_column(Text, default="")
    actual: Mapped[str] = mapped_column(Text, default="")  # what the tester saw, only written by people
    refs: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # How to run it, see app/testing/script.py. Without one, a person carries it out.
    script: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    changes_data: Mapped[bool] = mapped_column(default=False)
    # What it was written from. The test stays when that is deleted.
    document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    design_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("designs.id", ondelete="SET NULL"))
    engine: Mapped[str | None] = mapped_column(String(120))  # None: written by a person
    # New test cases are written in the style of the samples, see app/agents/test_cases/style.py
    sample: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = timestamp()

    document: Mapped[Document | None] = relationship()
    design: Mapped[Design | None] = relationship()


class TestEnvironment(Base):
    """Where a project's tests run."""

    __tablename__ = "test_environments"
    __test__ = False

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    app_url: Mapped[str | None] = mapped_column(String(500))
    api_url: Mapped[str | None] = mapped_column(String(500))
    variables: Mapped[str | None] = mapped_column(Text)  # JSON, encrypted, see app/security.py


class Change(Base):
    """A change to the application's code, to plan regression tests for."""

    __tablename__ = "changes"
    __table_args__ = (UniqueConstraint("project_id", "number"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    number: Mapped[int]
    title: Mapped[str] = mapped_column(String(300))
    url: Mapped[str | None] = mapped_column(Text)
    diff: Mapped[str] = mapped_column(Text, deferred=True)
    files: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list
    )  # see app/agents/regression/diff.py
    pipeline: Mapped[str | None] = mapped_column(String(200))  # the name of the key that a pipeline used
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = timestamp()


class RunStatus(StrEnum):
    queued = "queued"
    running = "running"
    done = "done"
    cancelled = "cancelled"
    failed = "failed"  # the run itself broke down, whatever the tests found


class Outcome(StrEnum):
    waiting = "waiting"
    running = "running"
    passed = "passed"
    failed = "failed"  # the application did something else than expected
    blocked = "blocked"  # the test could not be carried out
    skipped = "skipped"


class TestRun(Base):
    __tablename__ = "test_runs"
    __table_args__ = (UniqueConstraint("project_id", "number"),)
    __test__ = False

    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    number: Mapped[int]
    status: Mapped[RunStatus] = mapped_column(String(20), default=RunStatus.queued)
    error: Mapped[str | None] = mapped_column(Text)
    app_url: Mapped[str | None] = mapped_column(String(500))
    api_url: Mapped[str | None] = mapped_column(String(500))
    retries: Mapped[int] = mapped_column(default=0)
    parallel: Mapped[int] = mapped_column(default=1)
    change_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("changes.id", ondelete="SET NULL"), index=True
    )
    pipeline: Mapped[str | None] = mapped_column(String(200))  # the name of the key that a pipeline used
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = timestamp()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    results: Mapped[list["TestResult"]] = relationship(order_by="TestResult.position", passive_deletes=True)

    @property
    def folder(self) -> str:
        return f"{self.project_id}/runs/{self.id}/"


class TestResult(Base):
    """One test in one run. It keeps its own copy of the test, because tests change later."""

    __tablename__ = "test_results"
    __test__ = False

    id: Mapped[uuid.UUID] = uuid_pk()
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("test_runs.id", ondelete="CASCADE"), index=True)
    test_case_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("test_cases.id", ondelete="SET NULL"))
    position: Mapped[int]
    number: Mapped[int]
    title: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(30))
    script: Mapped[dict[str, Any]] = mapped_column(JSONB)
    outcome: Mapped[Outcome] = mapped_column(String(20), default=Outcome.waiting)
    attempts: Mapped[int] = mapped_column(default=0)
    message: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int | None]
    # Steps, request, answer, console and network, as app/testing/execute.py reports them.
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    files: Mapped[list[str]] = mapped_column(JSONB, default=list)

    @property
    def type(self) -> str:
        return self.script["type"]


class BugStatus(StrEnum):
    draft = "draft"  # written by the agent, and nobody has looked at it yet
    confirmed = "confirmed"
    fixed = "fixed"
    rejected = "rejected"  # not a bug: the same failure is not reported again


class Bug(Base):
    __tablename__ = "bugs"
    __table_args__ = (UniqueConstraint("project_id", "number"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    number: Mapped[int]
    status: Mapped[BugStatus] = mapped_column(String(20), default=BugStatus.draft)
    title: Mapped[str] = mapped_column(String(300))
    severity: Mapped[str] = mapped_column(String(10))
    priority: Mapped[str] = mapped_column(String(10))
    environment: Mapped[str] = mapped_column(Text, default="")
    steps: Mapped[list[str]] = mapped_column(JSONB, default=list)
    expected: Mapped[str] = mapped_column(Text, default="")
    actual: Mapped[str] = mapped_column(Text, default="")
    logs: Mapped[str] = mapped_column(Text, default="")
    root_cause: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[int | None]  # in the root cause, 0 to 100
    suggested_fix: Mapped[str] = mapped_column(Text, default="")
    # Copies, so that the report outlives the run.
    files: Mapped[list[str]] = mapped_column(JSONB, default=list)
    tests: Mapped[list[str]] = mapped_column(JSONB, default=list)  # such as “TC-19: …”
    # What the failures have in common, to recognize them in later runs. See app/agents/failures/evidence.py.
    signatures: Mapped[list[str]] = mapped_column(JSONB, default=list)
    occurrences: Mapped[int] = mapped_column(default=0)
    last_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("test_runs.id", ondelete="SET NULL"))
    last_run_number: Mapped[int | None]
    # Possible duplicates, best first. None: not looked for.
    matches: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True))
    external_key: Mapped[str | None] = mapped_column(String(100))
    external_url: Mapped[str | None] = mapped_column(Text)
    engine: Mapped[str | None] = mapped_column(String(120))  # None: written by a person
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = timestamp()
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # fixed, or not a bug

    @property
    def folder(self) -> str:
        return f"{self.project_id}/bugs/{self.id}/"


class TrackerKind(StrEnum):
    github = "github"
    jira = "jira"
    azure = "azure"


class Tracker(Base):
    """The issue tracker of a project: where bugs are sent, and where duplicates are looked for."""

    __tablename__ = "trackers"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[TrackerKind] = mapped_column(String(20))
    site: Mapped[str] = mapped_column(String(500))  # https://name.atlassian.net, or the Azure organization
    place: Mapped[str] = mapped_column(String(200))  # owner/repository, project key or project name
    email: Mapped[str] = mapped_column(String(320), default="")  # Jira only
    token: Mapped[str] = mapped_column(Text)  # encrypted, see app/security.py
    status: Mapped[JobStatus] = mapped_column(String(20), default=JobStatus.queued)
    error: Mapped[str | None] = mapped_column(Text)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Issue(Base):
    """A copy of an issue in the tracker, to compare new bugs with."""

    __tablename__ = "issues"
    __table_args__ = (UniqueConstraint("project_id", "key"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(100))
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text, default="")
    state: Mapped[str] = mapped_column(String(100))
    url: Mapped[str] = mapped_column(Text)


class ReleaseGate(Base):
    """What a project asks of a release. Without a row, the defaults apply."""

    __tablename__ = "release_gates"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    pass_rate: Mapped[int] = mapped_column(default=100)  # percent of the tests that ran
    severity: Mapped[str] = mapped_column(String(10), default="high")  # open bugs from here up block


class Assessment(Base):
    """A performance test, a security scan or a release to sign off. What came out is in its analysis."""

    __tablename__ = "assessments"
    __table_args__ = (UniqueConstraint("project_id", "agent", "number"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    agent: Mapped[Agent] = mapped_column(String(30))
    number: Mapped[int]
    title: Mapped[str] = mapped_column(String(300))
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # Of a release: what a person decided after reading the recommendation, with their name and the time.
    decision: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = timestamp()

    analysis: Mapped[Analysis] = relationship(uselist=False, passive_deletes="all")

    @property
    def folder(self) -> str:
        return f"{self.project_id}/assessments/{self.id}/"


class ActiveTesting(Base):
    """An owner's word that load tests and security checks may run against the project's addresses.

    It names the addresses it was given for, so it ends by itself when someone changes where tests run.
    """

    __tablename__ = "active_testing"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    app_url: Mapped[str | None] = mapped_column(String(500))
    api_url: Mapped[str | None] = mapped_column(String(500))
    max_users: Mapped[int] = mapped_column(default=20)
    metrics_url: Mapped[str | None] = mapped_column(String(500))  # Prometheus text, for CPU and memory
    allowed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    allowed_at: Mapped[datetime] = timestamp()


class QualityGates(Base):
    """What the sign-off asks for on top of the release gate. Without a row, the defaults apply."""

    __tablename__ = "quality_gates"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    gates: Mapped[dict[str, Any]] = mapped_column(JSONB)  # see app/agents/sign_off/schema.py


class ApiKey(Base):
    """Lets a build pipeline plan and run tests in one project, and nothing else."""

    __tablename__ = "api_keys"

    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = timestamp()
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Feedback(Base):
    """What people think of something an agent said. The agents read it the next time, see app/learning.py."""

    __tablename__ = "feedback"
    __table_args__ = (UniqueConstraint("project_id", "agent", "about"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    agent: Mapped[str] = mapped_column(String(30))
    about: Mapped[str] = mapped_column(String(64))  # a hash that is the same when the agent says it again
    subject: Mapped[str] = mapped_column(Text)  # what the agent said
    right: Mapped[bool | None]  # None: a person corrected a detail
    note: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = timestamp()


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_project_time", "project_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(400), default="")
    created_at: Mapped[datetime] = timestamp()

    user: Mapped[User | None] = relationship()
