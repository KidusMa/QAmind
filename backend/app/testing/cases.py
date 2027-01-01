"""A test case as the agents write it, before it is saved."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel

from app.testing.script import Script

Priority = Literal["high", "medium", "low"]


class Category(StrEnum):
    functional = "functional"
    negative = "negative"
    boundary = "boundary"
    security = "security"
    performance = "performance"
    accessibility = "accessibility"
    localization = "localization"
    compatibility = "compatibility"
    responsive = "responsive"
    visual = "visual"


class Datum(BaseModel):
    name: str
    value: str


class CaseDraft(BaseModel):
    title: str
    description: str = ""
    category: Category
    priority: Priority = "medium"
    preconditions: list[str] = []
    steps: list[str] = []
    test_data: list[Datum] = []
    expected: str = ""
    refs: list[str] = []
    script: Script | None = None
    changes_data: bool = False
