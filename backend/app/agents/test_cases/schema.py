from typing import Literal

from pydantic import BaseModel, Field

from app.testing.cases import Category, Datum, Priority


class WrittenCase(BaseModel):
    title: str = Field(description="The test scenario: what is checked, in at most fifteen words.")
    description: str = Field(
        description="What the test covers and why it matters, in one or two sentences. Don't repeat the title or the steps."
    )
    category: Category
    priority: Priority
    preconditions: list[str]
    steps: list[str] = Field(description="What the tester does, one action each, starting with a verb.")
    test_data: list[Datum] = Field(description="The exact values to use. Empty if none are needed.")
    expected: str = Field(description="What the tester can observe when the product is right.")
    requirement_ids: list[str] = Field(description="Ids such as REQ-3 from <requirements>. Empty if none.")
    browser: bool = Field(
        description="True if a browser can carry it out on the user interface with no human judgement."
    )


class Written(BaseModel):
    cases: list[WrittenCase]


class BrowserStep(BaseModel):
    action: Literal[
        "open", "size", "click", "fill", "choose", "check", "uncheck", "press", "see", "not_see", "address"
    ]
    kind: Literal["button", "link", "field", "heading", "tab", "text"] = Field(
        description="What the step acts on. Use text for open, size, press and address."
    )
    name: str = Field(
        description="The visible label or text. For open a path such as /login, for size such as 390x844, for "
        "press a key such as Enter or Tab, for address a part of the address."
    )
    value: str = Field(description="What to type for fill, the option for choose, otherwise empty.")


class Automation(BaseModel):
    case: int = Field(description="The number of the test case.")
    steps: list[BrowserStep] = Field(description="Empty if the case can't be automated reliably.")
    changes_data: bool = Field(description="True if running it creates, changes or deletes something.")


class Automated(BaseModel):
    automations: list[Automation]
