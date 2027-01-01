from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["critical", "high", "medium", "low"]
Priority = Literal["high", "medium", "low"]


class Verdict(StrEnum):
    defect = "defect"
    test = "test"
    environment = "environment"
    unstable = "unstable"


class Evidence(BaseModel):
    source: Literal[
        "message", "steps", "request", "answer", "console", "network", "page", "screenshot", "timing",
        "history", "requirement",
    ]  # fmt: skip
    quote: str = Field(
        description="Copied exactly from the material. For the screenshot, what can be seen there."
    )


class Finding(BaseModel):
    """What one group of failures comes from."""

    verdict: Verdict = Field(
        description="defect: the application is wrong. test: the test is wrong or out of date. "
        "environment: address, account, data or network. unstable: it sometimes passes."
    )
    title: str = Field(description="The problem in at most fifteen words, without the test's number.")
    root_cause: str = Field(
        description="The most probable cause, in one to three sentences. Say what is not known."
    )
    confidence: int = Field(description="0 to 100: how sure you are of the root cause, given the evidence.")
    evidence: list[Evidence]
    suggested_fix: str = Field(description="What to change, and where. One to three sentences.")


class Draft(BaseModel):
    """One bug report. It can cover several groups that have the same cause."""

    failures: list[int] = Field(description="The numbers of the failures it covers.")
    title: str = Field(description="What is wrong and where, in at most fifteen words. No test numbers.")
    severity: Severity
    priority: Priority
    steps: list[str] = Field(description="Steps for a person to see it happen, starting from nothing.")
    expected: str
    actual: str


class Drafts(BaseModel):
    bugs: list[Draft]


class Comparison(BaseModel):
    report: int = Field(description="The number of the new report.")
    issue: int = Field(description="The number of the existing issue.")
    probability: int = Field(description="0 to 100: how probable it is that both describe the same defect.")
    reason: str = Field(description="What is the same or different, in one sentence.")


class Comparisons(BaseModel):
    comparisons: list[Comparison]
