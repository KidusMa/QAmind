import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.agents.design.schema import DesignReport
from app.agents.failures.schema import Severity
from app.agents.requirements.schema import Report
from app.models import (
    Agent,
    BugStatus,
    DesignSource,
    DocumentKind,
    JobStatus,
    Outcome,
    Role,
    RunStatus,
    TrackerKind,
)
from app.splitting import Part
from app.testing.cases import Category, Datum, Priority
from app.testing.script import Script

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UserOut(Out):
    id: uuid.UUID
    name: str
    email: str


class ProjectOut(Out):
    id: uuid.UUID
    name: str
    description: str
    created_at: datetime
    role: Role
    document_count: int


class MemberOut(BaseModel):
    user: UserOut
    role: Role


class AuditOut(Out):
    id: int
    action: str
    target: str
    created_at: datetime
    user: UserOut | None


class DocumentOut(Out):
    id: uuid.UUID
    title: str
    kind: DocumentKind
    file_type: str
    size: int
    status: JobStatus
    error: str | None
    chunk_count: int
    part_count: int
    created_at: datetime


class DocumentText(DocumentOut):
    text: str | None


class ChunkOut(Part):
    text: str | None = Field(description="The context and the text of the part, if they were asked for.")


class StepOut(Out):
    name: str
    status: JobStatus
    detail: dict[str, Any]
    started_at: datetime
    finished_at: datetime | None


class AnalysisSummary(Out):
    id: uuid.UUID
    document_id: uuid.UUID
    engine: str
    status: JobStatus
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class AnalysisOut(AnalysisSummary):
    result: Report | None
    steps: list[StepOut]


class PassageOut(BaseModel):
    document_id: uuid.UUID
    document_title: str
    start: int
    end: int
    text: str
    score: float


class Answer(BaseModel):
    answer: str
    passages: list[PassageOut]


class DesignOut(Out):
    id: uuid.UUID
    title: str
    source: DesignSource
    figma_url: str | None
    screen_count: int
    imports: int
    imported_at: datetime | None
    status: JobStatus
    error: str | None
    created_at: datetime


class DesignListed(DesignOut):
    score: int | None = None
    verdict: str | None = None


class ReviewSummary(Out):
    id: uuid.UUID
    design_id: uuid.UUID
    engine: str
    status: JobStatus
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class ReviewOut(ReviewSummary):
    result: DesignReport | None
    steps: list[StepOut]


class DesignOptions(BaseModel):
    ai_model: bool
    figma_connected: bool
    tokens_name: str | None
    tokens_count: int


class GenerationOut(Out):
    id: uuid.UUID
    agent: Agent
    document_id: uuid.UUID | None
    design_id: uuid.UUID | None
    engine: str
    status: JobStatus
    error: str | None
    created_at: datetime
    result: dict[str, Any] | None
    steps: list[StepOut]


class TestCaseIn(BaseModel):
    __test__ = False

    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    description: str = Field("", max_length=10_000)
    category: Category
    priority: Priority
    preconditions: list[str] = Field([], max_length=100)
    steps: list[str] = Field([], max_length=100)
    test_data: list[Datum] = Field([], max_length=100)
    expected: str = Field("", max_length=10_000)
    actual: str = Field("", max_length=10_000)
    script: Script | None = None
    changes_data: bool = False


class TestCaseOut(Out):
    __test__ = False

    id: uuid.UUID
    number: int
    title: str
    description: str
    category: Category
    priority: Priority
    preconditions: list[str]
    steps: list[str]
    test_data: list[Datum]
    expected: str
    actual: str
    refs: list[str]
    script: dict[str, Any] | None
    changes_data: bool
    document_id: uuid.UUID | None
    design_id: uuid.UUID | None
    engine: str | None
    sample: bool
    created_at: datetime


class EnvironmentOut(BaseModel):
    app_url: str | None
    api_url: str | None
    variables: list[str]  # names only


class RunOut(Out):
    id: uuid.UUID
    number: int
    status: RunStatus
    error: str | None
    app_url: str | None
    api_url: str | None
    retries: int
    parallel: int
    change_id: uuid.UUID | None
    pipeline: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    counts: dict[Outcome, int]


class ResultSummary(Out):
    id: uuid.UUID
    test_case_id: uuid.UUID | None
    number: int
    title: str
    category: str
    type: str
    outcome: Outcome
    attempts: int
    message: str | None
    duration_ms: int | None


class ResultOut(ResultSummary):
    script: dict[str, Any]
    detail: dict[str, Any]
    files: list[str]


class InvestigationOut(Out):
    id: uuid.UUID
    engine: str
    status: JobStatus
    error: str | None
    created_at: datetime
    result: dict[str, Any] | None
    steps: list[StepOut]


class BugIn(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    severity: Severity
    priority: Priority
    environment: str = Field("", max_length=5000)
    steps: list[str] = Field([], max_length=100)
    expected: str = Field("", max_length=10_000)
    actual: str = Field("", max_length=10_000)
    root_cause: str = Field("", max_length=10_000)
    suggested_fix: str = Field("", max_length=10_000)
    logs: str = Field("", max_length=50_000)


class BugSummary(Out):
    id: uuid.UUID
    number: int
    status: BugStatus
    title: str
    severity: Severity
    priority: Priority
    occurrences: int
    last_run_number: int | None
    external_key: str | None
    external_url: str | None
    duplicate: int | None = None  # the highest probability among the matches
    created_at: datetime


class BugOut(BugSummary):
    environment: str
    steps: list[str]
    expected: str
    actual: str
    logs: str
    root_cause: str
    confidence: int | None
    suggested_fix: str
    files: list[str]
    tests: list[str]
    last_run_id: uuid.UUID | None
    matches: list[dict[str, Any]] | None
    engine: str | None


class TrackerOut(BaseModel):
    kind: TrackerKind
    name: str
    site: str
    place: str
    email: str
    status: JobStatus
    error: str | None
    synced_at: datetime | None
    issues: int


class ChangeSummary(Out):
    id: uuid.UUID
    number: int
    title: str
    url: str | None
    pipeline: str | None
    created_at: datetime
    status: JobStatus
    risk: int | None
    level: str | None
    chosen: int | None  # tests that are worth running for it


class PlanOut(Out):
    id: uuid.UUID
    engine: str
    status: JobStatus
    error: str | None
    created_at: datetime
    result: dict[str, Any] | None
    steps: list[StepOut]


class ChangeOut(BaseModel):
    id: uuid.UUID
    number: int
    title: str
    url: str | None
    pipeline: str | None
    created_at: datetime
    files: list[dict[str, Any]]
    plan: PlanOut
    runs: list[RunOut]


class FeedbackOut(Out):
    id: uuid.UUID
    agent: str
    about: str
    subject: str
    right: bool | None
    note: str
    created_at: datetime


class KeyOut(Out):
    id: uuid.UUID
    name: str
    created_at: datetime
    last_used_at: datetime | None


class AssessmentSummary(BaseModel):
    id: uuid.UUID
    agent: Agent
    number: int
    title: str
    created_at: datetime
    created_by: str | None  # a name
    status: JobStatus
    error: str | None
    finished_at: datetime | None
    engine: str
    # From the result, as far as this agent has it.
    summary: str | None = None
    verdict: str | None = None
    counts: dict[str, int] | None = None  # findings by severity
    parts: list[str] | None = None
    capacity: dict[str, Any] | None = None
    decision: dict[str, Any] | None = None


class AssessmentOut(AssessmentSummary):
    settings: dict[str, Any]
    result: dict[str, Any] | None
    steps: list[StepOut]


class PermissionOut(BaseModel):
    """Whether an owner allowed load tests and security checks for the addresses that tests use now."""

    allowed: bool
    app_url: str | None
    api_url: str | None
    max_users: int
    metrics_url: str | None
    allowed_by: str | None = None
    allowed_at: datetime | None = None
    other_token: bool  # a second test account, for checks of who can open what
