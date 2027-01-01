"""A design as the agent sees it: screens, and the layers on them in the order they are painted.

Figma describes a file as a deep tree with absolute positions. The checks need flat lists with positions
relative to the screen, so the tree is converted once, at import, and the result is stored.
"""

import re
from collections.abc import Iterator
from typing import Any

from pydantic import BaseModel

from app.agents.design.color import blend, to_hex
from app.errors import PermanentError

MAX_SCREENS = 40
_MAX_LAYERS = 4000  # per screen
_MIN_SIDE = 200  # smaller top-level frames are loose parts, not screens
_CONTAINERS = {"DOCUMENT", "CANVAS", "SECTION"}

_CONTROL = re.compile(
    r"\b(button|btn|cta|input|text ?field|search ?(?:field|box)|link|checkbox|radio|switch|toggle|select|dropdown|"
    r"combobox|chip|tab|fab|close|back|menu ?item|icon ?button)\b",
    re.I,
)
_NOT_CONTROL = re.compile(
    r"\b(group|bar|list|container|wrapper|row|section|label|text|icon|content|stack|header|background|bg)s?$",
    re.I,
)
_FIELD = re.compile(r"\b(input|text ?field|search ?(?:field|box)|select|dropdown|combobox)\b", re.I)


class Layer(BaseModel):
    id: str
    name: str
    type: str
    parent: int | None = None
    x: float
    y: float
    w: float
    h: float
    # A solid colour. `see_through` is its transparency with that of its parents, 1 meaning opaque.
    fill: str | None = None
    see_through: float = 1
    # An image or gradient, so the colour behind anything on top of it is unknown.
    picture: bool = False
    stroke: str | None = None
    radius: float = 0
    text: str | None = None
    font: str | None = None
    size: float | None = None
    weight: int = 400
    # Of text. None in designs that were imported before these were kept.
    line: float | None = None  # line height
    tracking: float | None = None  # letter spacing
    align: str = "LEFT"
    middle: bool = False  # the words are in the middle of a box that is higher than they are
    hug: bool = False  # the box is as wide as its words, rather than drawn at some width
    # Shared styles or variables decide these, rather than a value typed in by hand.
    styled_fill: bool = False
    styled_text: bool = False
    spacing: list[float] = []
    component: str | None = None
    control: bool = False
    field: bool = False


class Screen(BaseModel):
    id: str
    name: str
    page: str = ""
    width: float
    height: float
    image: str | None = None  # file name under the design's storage folder
    layers: list[Layer] = []


class ComponentSet(BaseModel):
    name: str
    values: list[str]  # every variant value, such as "hover" or "disabled"


class Snapshot(BaseModel):
    screens: list[Screen]
    component_sets: list[ComponentSet] = []

    @property
    def has_layers(self) -> bool:
        return any(s.layers for s in self.screens)


def find_screens(root: dict[str, Any], page: str = "") -> Iterator[tuple[str, dict[str, Any]]]:
    """Top-level frames, looking inside pages, sections and frames that only hold other screens."""
    if root["type"] == "CANVAS":
        page = root["name"]
    for node in root.get("children", []) if root["type"] in _CONTAINERS else [root]:
        if node.get("visible", True) is False:
            continue
        if node["type"] in _CONTAINERS:
            yield from find_screens(node, page)
        elif node["type"] in {"FRAME", "INSTANCE"} and _is_screen(node):
            inner = [c for c in node.get("children", []) if c.get("visible", True)]
            if len(inner) > 1 and all(c["type"] == "FRAME" and _is_screen(c, 320, 480) for c in inner):
                yield from ((page, c) for c in inner)
            else:
                yield page, node


def _is_screen(node: dict[str, Any], width: float = _MIN_SIDE, height: float = _MIN_SIDE) -> bool:
    box = node.get("absoluteBoundingBox") or {}
    return (box.get("width") or 0) >= width and (box.get("height") or 0) >= height


def check_count(count: int) -> None:
    if count == 0:
        raise PermanentError(
            "No screens were found. Link to a page, a section or a frame that holds screens."
        )
    if count > MAX_SCREENS:
        raise PermanentError(
            f"This holds {count} screens and a review covers at most {MAX_SCREENS}. Link to one page or section."
        )


def from_figma(roots: list[dict[str, Any]], components: dict, component_sets: dict) -> Snapshot:
    names = {
        key: component_sets.get(c.get("componentSetId"), {}).get("name") or c["name"]
        for key, c in components.items()
    }
    found = [pair for root in roots for pair in find_screens(root)]
    check_count(len(found))
    screens = [_screen(page, node, names) for page, node in found]
    return Snapshot(screens=screens, component_sets=[s for root in roots for s in _component_sets(root)])


def _component_sets(node: dict[str, Any]) -> Iterator[ComponentSet]:
    if node["type"] == "COMPONENT_SET":
        # Variants are named like "State=Hover, Size=Large".
        values = {
            part.split("=")[1].strip().lower()
            for variant in node.get("children", [])
            for part in variant["name"].split(",")
            if "=" in part
        }
        yield ComponentSet(name=node["name"], values=sorted(values))
        return
    for child in node.get("children", []):
        yield from _component_sets(child)


def _screen(page: str, node: dict[str, Any], component_names: dict[str, str]) -> Screen:
    origin = node["absoluteBoundingBox"]
    layers: list[Layer] = []

    def add(n: dict[str, Any], parent: int | None, opacity: float, inside_control: bool) -> None:
        box = n.get("absoluteBoundingBox")
        if n.get("visible", True) is False or not box or len(layers) >= _MAX_LAYERS:
            return
        opacity *= n.get("opacity", 1)
        fill, alpha, picture = _paint(n.get("fills") or [])
        stroke, _, _ = _paint(n.get("strokes") or [])
        style = n.get("style") or {}
        styles, variables = n.get("styles") or {}, n.get("boundVariables") or {}
        component = component_names.get(n.get("componentId", ""))
        control = not inside_control and parent is not None and _is_control(n, component)
        layers.append(
            Layer(
                id=n["id"],
                name=n["name"],
                type=n["type"],
                parent=parent,
                x=round(box["x"] - origin["x"], 2),
                y=round(box["y"] - origin["y"], 2),
                w=round(box["width"] or 0, 2),
                h=round(box["height"] or 0, 2),
                fill=fill,
                see_through=round(alpha * opacity, 4),
                picture=picture,
                stroke=stroke,
                radius=n.get("cornerRadius") or (n.get("rectangleCornerRadii") or [0])[0],
                text=n.get("characters") if n["type"] == "TEXT" else None,
                font=style.get("fontFamily"),
                size=style.get("fontSize"),
                weight=round(style.get("fontWeight") or 400),
                line=style.get("lineHeightPx"),
                tracking=(style.get("letterSpacing") or 0) if style else None,
                align=style.get("textAlignHorizontal") or "LEFT",
                middle=style.get("textAlignVertical") == "CENTER",
                hug=style.get("textAutoResize") == "WIDTH_AND_HEIGHT",
                styled_fill="fill" in styles or "fills" in styles or "fills" in variables,
                styled_text="text" in styles or "fontSize" in variables,
                spacing=_spacing(n),
                component=component,
                control=control,
                field=control and bool(_FIELD.search(f"{n['name']} {component or ''}")),
            )
        )
        index = len(layers) - 1
        for child in n.get("children", []):
            add(child, index, opacity, inside_control or control)

    add(node, None, 1, False)
    return Screen(
        id=node["id"],
        name=node["name"],
        page=page,
        width=origin["width"],
        height=origin["height"],
        layers=layers,
    )


def _is_control(node: dict[str, Any], component: str | None) -> bool:
    if node["type"] in {"TEXT", "VECTOR", "LINE", "SECTION"}:
        return False
    if node.get("transitionNodeID") or any(
        (i.get("trigger") or {}).get("type") in {"ON_CLICK", "ON_PRESS"}
        for i in node.get("interactions") or []
    ):
        return True
    names = [re.sub(r"[/_\-]+", " ", n).strip() for n in (node["name"], component) if n]
    return any(_CONTROL.search(n) and not _NOT_CONTROL.search(n) for n in names)


def _paint(paints: list[dict[str, Any]]) -> tuple[str | None, float, bool]:
    """The colour that several stacked fills add up to, its opacity, and whether any of them is a picture."""
    color: str | None = None
    alpha = 0.0
    for paint in paints:
        if paint.get("visible", True) is False:
            continue
        if paint["type"] != "SOLID":
            return None, 1, True
        c = paint["color"]
        own, own_alpha = to_hex(c["r"], c["g"], c["b"]), c.get("a", 1) * paint.get("opacity", 1)
        color = blend(own, own_alpha, color) if color and alpha == 1 else own
        alpha = own_alpha + alpha * (1 - own_alpha)
    return color, alpha if color else 1, False


def _spacing(node: dict[str, Any]) -> list[float]:
    if node.get("layoutMode") not in {"HORIZONTAL", "VERTICAL"}:
        return []
    values = [node.get(k, 0) for k in ("paddingLeft", "paddingRight", "paddingTop", "paddingBottom")]
    if len(node.get("children", [])) > 1 and node.get("primaryAxisAlignItems") != "SPACE_BETWEEN":
        values.append(node.get("itemSpacing", 0))
    return sorted({round(v, 2) for v in values if v > 0})
