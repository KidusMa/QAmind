from typing import Any, Literal

from pydantic import BaseModel, Field

from app.agents.findings import Finding

Kind = Literal["load", "scalability", "stress", "endurance"]


class Limits(BaseModel):
    """What counts as fast and reliable enough. Set under Settings, with the quality gates."""

    p95_ms: int
    error_rate: float  # percent


class Stage(BaseModel):
    name: str  # start, ramp, hold, step or recovery
    users: int
    seconds: float


class Load(BaseModel):
    """One request of the mix that the users send."""

    name: str
    method: str
    url: str
    headers: dict[str, str]
    body: str | None = None
    ok: list[int] = []  # empty: everything below 400


class Plan(BaseModel):
    """What the load generator gets. It holds real tokens, so it is never stored."""

    requests: list[Load]
    stages: list[Stage]
    pause_ms: int
    limits: Limits
    stop_when_broken: bool = False
    metrics_url: str | None = None


class Stats(BaseModel):
    count: int
    errors: int
    error_rate: float
    p50: float
    p95: float
    p99: float
    max: float
    kb: float = 0  # the average answer


class StageResult(Stage):
    rps: float
    stats: Stats
    statuses: dict[str, int] = {}
    requests: dict[str, Stats] = {}
    own_cpu: float = 0  # how busy the load generator was, 0 to 1


class Measured(BaseModel):
    stages: list[StageResult]
    windows: list[dict[str, float]]  # users, requests a second, p50, p95 and errors over time
    resources: list[dict[str, float]]
    uncompressed: list[str] = []
    stopped: str | None = None  # why it ended early


class PerformanceReport(BaseModel):
    kind: Kind
    summary: str
    verdict: Literal["passed", "failed"]
    limits: Limits
    capacity: dict[str, Any] | None = None  # the most users and requests a second within the limits
    main: int  # the stage that the verdict is about
    measured: Measured
    findings: list[Finding]
    resources: dict[str, Any] | None = None
    notes: list[str] = []


# --- What the model answers -------------------------------------------------------------------------------


class Tip(BaseModel):
    finding: int = Field(description="The number of the finding.")
    recommendation: str = Field(
        description="What to look at and change, most promising first, in two to four sentences."
    )


class Advice(BaseModel):
    summary: str = Field(
        description="What the measurements say about the application, in two to four sentences."
    )
    tips: list[Tip]
