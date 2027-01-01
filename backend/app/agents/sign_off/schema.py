from typing import Literal

from pydantic import BaseModel, Field

from app.agents.findings import Severity

Area = Literal[
    "functional", "api", "ui", "regression", "performance", "security", "accessibility", "coverage", "bugs", "manual",
    "other",
]  # fmt: skip
AREAS: dict[Area, str] = {
    "functional": "Functional tests",
    "api": "API tests",
    "ui": "User interface tests",
    "regression": "Regression tests",
    "performance": "Performance",
    "security": "Security",
    "accessibility": "Accessibility",
    "coverage": "Requirements with a test",
    "bugs": "Open bugs",
    "manual": "Tests by hand",
    "other": "Languages, browsers and screen sizes",
}
# passed and failed: there is evidence. warning: there is some, with a gap. missing: nobody looked.
State = Literal["passed", "warning", "failed", "missing"]
Verdict = Literal["go", "conditions", "no_go"]


class Gates(BaseModel):
    """What a release has to meet. The pass rate and the severity of bugs stay in the release gate."""

    required: list[Area] = ["functional", "api", "regression", "performance", "security", "bugs"]
    p95_ms: int = Field(1000, ge=1, le=60_000)
    error_rate: float = Field(1.0, ge=0, le=100)
    security_severity: Severity = "high"
    accessibility: int = Field(85, ge=0, le=100)
    coverage: int = Field(80, ge=0, le=100)
    max_age_days: int = Field(14, ge=1, le=365)


class Evidence(BaseModel):
    """What the platform knows about one area."""

    area: Area
    title: str
    state: State
    detail: str
    facts: list[str] = []
    problems: list[str] = []  # the most important ones by name
    action: str = ""  # how to get rid of the problem or the gap
    # The page to look at, below the project's address.
    link: str | None = None
    at: str | None = None  # when the evidence is from
    agents: list[str] = []  # who produced it
    blocks_when_missing: bool = True


class Gate(BaseModel):
    area: Area
    title: str
    required: bool
    state: State
    effect: Literal["none", "condition", "blocks"]
    reason: str


class Condition(BaseModel):
    title: str
    action: str
    area: Area


class SignOffReport(BaseModel):
    verdict: Verdict
    summary: str
    gates: list[Gate]
    evidence: list[Evidence]
    blockers: list[Condition]
    conditions: list[Condition]
    known: int  # areas with evidence
    settings: Gates
    pass_rate: int
    bug_severity: str
    accepted: list[str] = []  # findings that a person called wrong, and that don't count
    change: str | None = None
    notes: list[str] = []
