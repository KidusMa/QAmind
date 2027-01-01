"""What the design agent produces: first what the model is asked for, then the one report the interface reads."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["high", "medium", "low"]
Area = Literal["accessibility", "consistency", "layout"]


class ScreenState(StrEnum):
    loading = "loading"
    empty = "empty"
    error = "error"
    offline = "offline"
    success = "success"
    timeout = "timeout"
    session_expired = "session_expired"
    permission_denied = "permission_denied"


STATE_LABELS = {
    ScreenState.loading: "Loading",
    ScreenState.empty: "Empty",
    ScreenState.error: "Error",
    ScreenState.offline: "Offline",
    ScreenState.success: "Success",
    ScreenState.timeout: "Timeout",
    ScreenState.session_expired: "Session expired",
    ScreenState.permission_denied: "Permission denied",
}


# --- What the model answers ------------------------------------------------------------------------------


class Spot(BaseModel):
    screen: int = Field(description="The screen's number.")
    layer_id: str = Field(
        description="Id of the layer, copied from <layers>. Empty if none fits or the screen has no layers."
    )
    left: int = Field(description="Edges of the area on the image, from 0 to 1000 across its width.")
    top: int = Field(description="From 0 to 1000 down its height.")
    right: int
    bottom: int


class Observation(BaseModel):
    area: Area
    title: str = Field(description="Three to nine words that name the problem.")
    problem: str = Field(description="What is wrong and who it affects, in one or two sentences.")
    fix: str = Field(description="What the designer should change.")
    standard: str = Field(description="The WCAG 2.2 criterion, such as '1.4.1 Use of Color', or empty.")
    severity: Severity
    spots: list[Spot]


class ScreenNote(BaseModel):
    screen: int
    purpose: str = Field(
        description="What a person does here, and the main content and controls, in one or two sentences."
    )
    states: list[ScreenState] = Field(description="States this screen itself shows. Usually empty.")


class Look(BaseModel):
    screens: list[ScreenNote]
    observations: list[Observation]


class MissingState(BaseModel):
    state: ScreenState
    title: str = Field(description="Three to nine words.")
    reason: str = Field(description="When a person meets this state here, and what goes wrong without it.")
    design: str = Field(description="What the screen should show and offer.")
    severity: Severity
    screens: list[int] = Field(description="The screens that need it.")


class MissingPart(BaseModel):
    title: str = Field(description="The screen or control that is absent, in three to nine words.")
    reason: str = Field(description="Why it is needed. Name the requirement if one calls for it.")
    severity: Severity
    screens: list[int]


class UiTest(BaseModel):
    title: str
    category: Literal["functional", "negative", "boundary", "accessibility", "responsive", "visual"]
    preconditions: list[str]
    steps: list[str]
    expected: str
    screens: list[int]


class Task(BaseModel):
    task: str = Field(description="One task for the developer who builds this, starting with a verb.")
    screens: list[int]


class Conclusion(BaseModel):
    summary: str = Field(
        description="What was designed and whether it can be built as it is, in two to four sentences."
    )
    missing_states: list[MissingState]
    missing_parts: list[MissingPart]
    test_cases: list[UiTest]
    checklist: list[Task]


# --- What people see -------------------------------------------------------------------------------------


class Section(StrEnum):
    accessibility = "accessibility"
    consistency = "consistency"
    layout = "layout"
    missing = "missing"
    tests = "tests"
    checklist = "checklist"


class Place(BaseModel):
    screen: int
    label: str = ""
    # Left, top, width and height as fractions of the screen. None means the whole screen.
    box: tuple[float, float, float, float] | None = None
    approximate: bool = False  # estimated by the model from the picture


class Item(BaseModel):
    id: str = ""
    section: Section
    title: str
    detail: str = ""
    severity: Severity | None = None
    suggestion: str = ""
    standard: str = ""
    measured: bool = False  # calculated from the design file rather than judged by a model
    category: str = ""
    preconditions: list[str] = []
    steps: list[str] = []
    expected: str = ""
    places: list[Place] = []
    place_count: int = 0  # how many there are, when `places` holds only the first ones


class StateCoverage(BaseModel):
    state: ScreenState
    status: Literal["shown", "missing", "not_needed"]
    screens: list[int] = []


class CategoryScore(BaseModel):
    section: Section
    score: int | None  # None: not reviewed, so it does not count


class Score(BaseModel):
    total: int
    verdict: Literal["ready", "needs_work", "not_ready"]
    categories: list[CategoryScore]


class ReportScreen(BaseModel):
    number: int
    name: str
    page: str = ""
    width: float
    height: float
    image: str | None
    purpose: str = ""


class Source(BaseModel):
    document_id: str
    title: str
    start: int
    end: int


class DesignReport(BaseModel):
    summary: str
    score: Score
    screens: list[ReportScreen]
    states: list[StateCoverage]
    items: list[Item]
    notes: list[str] = []  # what could not be checked
    sources: list[Source] = []
