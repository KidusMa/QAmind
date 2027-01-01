from typing import Literal

from pydantic import BaseModel

from app.agents.findings import Finding, Severity

Category = Literal[
    "missing", "extra", "text", "typography", "color", "size", "spacing", "alignment", "shape", "layout"
]


class Spot(BaseModel):
    """One place where a difference shows. Boxes are x, y, width and height in the pixels of the design."""

    screen: int  # position in the report's list of screens
    design: list[float] | None = None
    page: list[float] | None = None


class Difference(Finding):
    expected: str = ""  # in the design
    actual: str = ""  # on the page
    spots: list[Spot] = []


class ScreenResult(BaseModel):
    number: int  # of the screen in the design
    name: str
    width: float
    height: float
    image: str | None  # the picture of the design, as “import/screen”
    page_height: float
    url: str
    things: int  # texts, boxes and pictures in the design
    found: int  # how many of them are on the page


class VisualReport(BaseModel):
    summary: str
    verdict: Literal["passed", "failed"]
    counts: dict[Severity, int]
    screens: list[ScreenResult]
    findings: list[Difference]
    notes: list[str] = []


# What still counts as the same, in pixels where nothing else is said.
LIMITS = {
    "position": 2.0,
    "size": 2.0,
    "size_share": 0.02,
    "font_size": 0.5,
    "line_height": 1.0,
    "letter_spacing": 0.3,
    "weight": 50,
    "radius": 1.0,
    "color": 2.0,  # OKLab distance times 100. Most people see no difference below it.
    "moved": 4.0,
}
