"""What each stage of the agent produces.

Every item carries a `quote` copied from the document. Quotes are checked against the text afterwards, so
a reader can tell a finding that points at real wording from one that does not.
"""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["high", "medium", "low"]


class Actor(BaseModel):
    name: str
    role: str = Field(description="What this actor does in the product, in one sentence.")
    quote: str = Field(description="Exact words from the document, or an empty string.")


class BusinessRule(BaseModel):
    statement: str
    quote: str = Field(description="Exact words from the document.")


class Requirement(BaseModel):
    title: str = Field(description="Three to eight words.")
    statement: str
    acceptance_criteria: list[str] = Field(description="Only criteria the document states. Empty if none.")
    quote: str = Field(description="Exact words from the document.")


class Extraction(BaseModel):
    summary: str = Field(description="What is being built, for whom and why, in two to four sentences.")
    actors: list[Actor]
    business_rules: list[BusinessRule]
    requirements: list[Requirement]


class Summary(BaseModel):
    summary: str = Field(description="What is being built, for whom and why, in two to four sentences.")


class Ambiguity(BaseModel):
    title: str = Field(description="Three to eight words.")
    problem: str = Field(description="The different ways this can be read, and what goes wrong.")
    question: str = Field(description="The question to put to the product owner.")
    severity: Severity
    requirement_ids: list[str]
    quote: str = Field(description="Exact words from the document.")


class Gap(BaseModel):
    title: str = Field(description="Three to eight words.")
    detail: str = Field(description="What is missing and why it matters.")
    severity: Severity
    requirement_ids: list[str] = Field(description="Requirements this affects. Can be empty.")


class CriteriaGap(BaseModel):
    requirement_id: str
    detail: str = Field(description="What cannot be tested today.")
    suggested_criteria: list[str] = Field(description="Testable criteria in Given / When / Then form.")


class Risk(BaseModel):
    title: str = Field(description="Three to eight words.")
    detail: str = Field(description="What could go wrong, and how to reduce it.")
    severity: Severity
    requirement_ids: list[str]
    quote: str = Field(description="Exact words from the document, or an empty string.")


class Improvement(BaseModel):
    title: str = Field(description="Three to eight words.")
    reason: str
    suggested_text: str = Field(description="Replacement wording, ready to paste.")
    quote: str = Field(description="The exact words to replace.")


class ChecklistItem(BaseModel):
    task: str = Field(description="One implementation or verification task, starting with a verb.")
    requirement_ids: list[str]


class Review(BaseModel):
    ambiguities: list[Ambiguity]
    missing_requirements: list[Gap]
    missing_criteria: list[CriteriaGap]
    risks: list[Risk]
    improvements: list[Improvement]
    checklist: list[ChecklistItem]


class Section(StrEnum):
    actors = "actors"
    rules = "rules"
    requirements = "requirements"
    ambiguities = "ambiguities"
    missing = "missing"
    criteria = "criteria"
    risks = "risks"
    improvements = "improvements"
    checklist = "checklist"


class Item(BaseModel):
    """The one shape the interface and exports deal with."""

    id: str
    section: Section
    title: str
    detail: str = ""
    severity: Severity | None = None
    question: str | None = None
    suggestion: str | None = None
    points: list[str] = []
    refs: list[str] = []
    quote: str = ""
    start: int | None = None
    end: int | None = None


class Source(BaseModel):
    document_id: str
    title: str
    start: int
    end: int


class Report(BaseModel):
    summary: str
    items: list[Item]
    sources: list[Source] = []
