"""What a person sees, in the same terms on both sides: texts, boxes and pictures, from a design and from a page."""

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from app.agents.design.color import blend, difference
from app.agents.design.snapshot import Layer, Screen

SAME_COLOR = 2.0  # see color.difference
_ICON_SIDE = 64
_MIN_SIDE = 4  # thinner things are lines
_DRAWN = {"VECTOR", "BOOLEAN_OPERATION", "STAR", "LINE", "REGULAR_POLYGON"}
# Phones draw these, so a web page never has them.
_SYSTEM = re.compile(r"\b(status ?bar|home ?indicator|notch|dynamic ?island|safari|browser ?bar)\b", re.I)


class PageUnit(BaseModel):
    kind: Literal["text", "box", "picture"]
    name: str = ""
    x: float
    y: float
    w: float
    h: float
    text: str = ""
    fill: str | None = None
    alpha: float = 1
    picture: bool = False
    stroke: str | None = None
    radius: float = 0
    font: str = ""  # that the browser drew with
    wanted: str = ""  # that the style asks for first
    size: float = 0
    weight: int = 400
    line: float | None = None
    lines: int = 1
    tracking: float | None = None


class PageCapture(BaseModel):
    """A page as the runner read it, next to its screenshot."""

    url: str
    width: int
    height: float
    wide: float  # how far the content reaches to the right
    fill: str  # behind everything
    moved: float = 0  # the furthest that something jumped while the page appeared
    units: list[PageUnit]


@dataclass(eq=False)
class Unit:
    kind: str
    name: str
    x: float
    y: float
    w: float
    h: float
    text: str = ""
    color: str | None = None  # as it looks, with what shines through. None: not one colour
    fill: str | None = None
    alpha: float = 1
    picture: bool = False
    stroke: str | None = None
    radius: float = 0
    font: str = ""
    wanted: str = ""
    size: float = 0
    weight: int = 400
    line: float | None = None
    lines: int | None = 1
    tracking: float | None = None
    align: str = ""  # of a text whose box is wider than its words. Empty: every edge is known
    outer: tuple[float, float] | None = (
        None  # the largest size that an icon may have, with the room around it
    )
    home: "Unit | None" = None  # the smallest box around it

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def center(self) -> tuple[float, float]:
        return self.x + self.w / 2, self.y + self.h / 2

    @property
    def box(self) -> list[float]:
        return [round(v, 1) for v in (self.x, self.y, self.w, self.h)]

    def homes(self):
        up = self.home
        while up:
            yield up
            up = up.home


@dataclass
class Side:
    units: list[Unit]
    width: float
    height: float
    fill: str
    top: float = 0  # where the page begins, below a phone's status bar


def of_design(screen: Screen) -> Side:
    layers = screen.layers
    children: dict[int, list[int]] = {}
    for i, layer in enumerate(layers):
        if layer.parent is not None:
            children.setdefault(layer.parent, []).append(i)
    units: list[Unit] = []
    top = 0.0

    def below(i: int) -> list[Layer]:
        return [x for c in children.get(i, []) for x in (layers[c], *below(c))]

    def visit(i: int) -> None:
        nonlocal top
        x = layers[i]
        if i and _SYSTEM.search(re.sub(r"[/_\-]+", " ", x.name)):
            if x.y < 5 and x.h < 100:
                top = max(top, x.y + x.h)
            return
        at = {"name": x.name, "x": x.x, "y": x.y, "w": x.w, "h": x.h}
        seen = x.see_through > 0.02
        inside = below(i)
        words = any(k.text for k in inside)
        if x.type == "TEXT":
            if seen and x.text and x.text.strip():
                units.append(_text(x))
            return
        drawn = [k for k in (x, *inside) if k.type in _DRAWN]
        if i and drawn and not words and max(x.w, x.h) <= _ICON_SIDE:
            if not (x.fill or x.stroke or x.picture) or x.type in _DRAWN:
                x0, y0 = min(k.x for k in drawn), min(k.y for k in drawn)
                w, h = max(k.x + k.w for k in drawn) - x0, max(k.y + k.h for k in drawn) - y0
                units.append(Unit("picture", x.name, x0, y0, w, h, color=x.fill, outer=(x.w, x.h)))
                return
        if i and x.type in _DRAWN:
            if min(x.w, x.h) >= _MIN_SIDE:
                units.append(Unit("picture", x.name, x.x, x.y, x.w, x.h))
            return
        if i and x.picture and not words:
            units.append(Unit("picture", **at))
            return
        if i and seen and (x.fill or x.stroke or x.picture):
            radius = min(x.w, x.h) / 2 if x.type == "ELLIPSE" else min(x.radius, x.w / 2, x.h / 2)
            units.append(
                Unit(
                    "box",
                    **at,
                    fill=x.fill,
                    alpha=x.see_through,
                    picture=x.picture,
                    stroke=x.stroke,
                    radius=radius,
                )
            )
        for c in children.get(i, []):
            visit(c)

    if layers:
        visit(0)
    behind = layers[0].fill if layers and layers[0].fill else "#ffffff"
    return _arrange(units, screen.width, screen.height, behind, top)


def _text(x: Layer) -> Unit:
    y, h, lines = x.y, x.h, None
    if x.line:
        lines = max(1, round(h / x.line))
        if abs(lines * x.line - h) > 2:  # a box of some height, that doesn't say how many lines it holds
            h, y, lines = (x.line, y + (h - x.line) / 2, 1) if x.middle else (x.line, y, None)
    return Unit(
        "text", x.name, x.x, y, x.w, h, text=" ".join((x.text or "").split()), fill=x.fill, alpha=x.see_through,
        picture=x.picture, font=x.font or "", size=x.size or 0, weight=x.weight, line=x.line, lines=lines,
        tracking=x.tracking, align="" if x.hug else x.align,
    )  # fmt: skip


def of_page(page: PageCapture) -> Side:
    units = [Unit(**u.model_dump()) for u in page.units]
    return _arrange(units, page.width, page.height, page.fill, 0)


def _arrange(units: list[Unit], width: float, height: float, behind: str, top: float) -> Side:
    """Work out what sits in what, and leave out what nobody can see: lines, and boxes in the colour behind them."""
    kept: list[Unit] = []
    for u in units:
        across, down = u.center
        if not (0 <= across <= width * 1.5 and 0 <= down <= height):
            continue
        around = [
            b for b in kept
            if b.kind == "box" and b.w * b.h > u.w * u.h and b.x - 1 <= across <= b.right + 1
            and b.y - 1 <= down <= b.bottom + 1
        ]  # fmt: skip
        u.home = min(around, key=lambda b: b.w * b.h, default=None)
        under = u.home.color if u.home else behind
        if u.kind == "box":
            if u.picture:
                u.color = None
            elif u.fill and (under or u.alpha > 0.98):
                u.color = blend(u.fill, u.alpha, under or u.fill)
            else:
                u.color = under
            if not u.stroke and not u.picture and u.w >= width * 0.95 and u.h >= height * 0.95 and not u.home:
                behind = u.color or behind  # a page often paints its background on an element of its own
                continue
            plain = u.color and under and difference(u.color, under) < 0.5
            if (plain and not u.stroke) or min(u.w, u.h) < _MIN_SIDE:
                continue
        elif u.kind == "text":
            if u.fill and not u.picture and (under or u.alpha > 0.98):
                u.color = blend(u.fill, u.alpha, under or u.fill)
        elif max(u.w, u.h) < _MIN_SIDE or min(u.w, u.h) < 1:
            continue
        kept.append(u)
    return Side(kept, width, height, behind, top)
