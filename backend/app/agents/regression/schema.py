from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field

Severity = Literal["high", "medium", "low"]


class Level(StrEnum):
    must = "must"
    should = "should"
    optional = "optional"


# --- What the model answers -------------------------------------------------------------------------------


class Area(BaseModel):
    name: str = Field(description="A part of the product as its users know it, in two to five words.")
    effect: str = Field(description="What may behave differently there, in one or two sentences.")
    files: list[str] = Field(description="Changed files behind it, exactly as they are named.")


class ChangeRisk(BaseModel):
    kind: Literal["security", "business", "data", "validation", "performance", "compatibility", "other"]
    title: str = Field(description="What could go wrong, in one short sentence.")
    severity: Severity


class Pick(BaseModel):
    test: int = Field(description="The number of the test.")
    relevance: int = Field(description="0 to 100: how likely this change is to make the test fail or matter.")
    reason: str = Field(description="Why, in one short sentence that names what changed.")


class Gap(BaseModel):
    title: str = Field(
        description="A test that is missing, as a title such as “A transfer of 0 EUR is refused”."
    )
    reason: str = Field(description="What changed that no existing test checks, in one sentence.")


class Impact(BaseModel):
    summary: str = Field(description="What the change does and what it can affect, in two to four sentences.")
    areas: list[Area]
    risks: list[ChangeRisk]
    tests: list[Pick]
    gaps: list[Gap]


# --- What the graph works with ----------------------------------------------------------------------------


class Candidate(BaseModel):
    """A test of the project, with what earlier runs say about it."""

    id: str
    number: int
    title: str
    category: str
    priority: str
    type: Literal["browser", "api", "manual"]
    text: str  # steps and expected result
    method: str = ""  # of an API test
    path: str = ""
    changes_data: bool = False
    duration_ms: int | None = None
    outcomes: list[str] = []  # newest first
    open_bugs: list[int] = []
    failed_with: list[str] = []  # files whose earlier changes made it fail


class Planned(BaseModel):
    id: str
    number: int
    title: str
    category: str
    type: str
    changes_data: bool
    duration_ms: int | None
    level: Level
    score: int
    reasons: list[str]


class Factor(BaseModel):
    title: str
    points: int


class Risk(BaseModel):
    score: int
    level: Severity
    factors: list[Factor]


class Plan(BaseModel):
    summary: str
    risk: Risk
    areas: list[Area]
    dependencies: list[dict[str, Any]]
    tests: list[Planned]  # in the order to run them
    gaps: list[Gap]
    notes: list[str]
