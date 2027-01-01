"""Read a design system from a tokens file.

Accepts the Design Tokens Community Group format (`$value`), Style Dictionary and Tokens Studio (`value`).
"""

import json
import re
from typing import Any

from pydantic import BaseModel

from app.agents.design import color
from app.errors import PermanentError

_ALIAS = re.compile(r"^\{([^}]+)\}$")
_NUMBER = re.compile(r"^(-?[\d.]+)\s*(px|rem|em|pt|dp|sp)?$")
_WHICH = [  # checked in order against the token's type and path
    ("font_sizes", re.compile(r"font-?_?sizes?|text-?size", re.I)),
    ("families", re.compile(r"font-?_?famil", re.I)),
    ("radii", re.compile(r"radius|radii|rounded|corner", re.I)),
    ("spacing", re.compile(r"spac|gap|padding|margin|inset", re.I)),
]


class Tokens(BaseModel):
    colors: dict[str, str] = {}  # name to #rrggbb
    spacing: list[float] = []
    font_sizes: list[float] = []
    radii: list[float] = []
    families: list[str] = []

    @property
    def count(self) -> int:
        return sum(len(v) for v in (self.colors, self.spacing, self.font_sizes, self.radii, self.families))


def parse(data: bytes) -> Tokens:
    try:
        tree = json.loads(data)
    except ValueError as exc:
        raise PermanentError("This is not a valid JSON file.") from exc
    flat: dict[str, tuple[str, Any]] = {}
    try:
        _flatten(tree, (), "", flat)
    except RecursionError as exc:
        raise PermanentError("This file is nested too deeply.") from exc

    result = Tokens()
    numbers: dict[str, set[float]] = {"font_sizes": set(), "radii": set(), "spacing": set()}
    families: set[str] = set()

    def family(value: Any) -> None:
        value = value[0] if isinstance(value, list) and value else value
        if isinstance(value, str):
            families.add(value.split(",")[0].strip().strip("'\""))

    for path, (kind, value) in flat.items():
        value = _resolve(value, flat)
        if isinstance(value, dict) and (kind == "typography" or "fontSize" in value):
            if (size := _pixels(_resolve(value.get("fontSize"), flat))) is not None:
                numbers["font_sizes"].add(size)
            family(_resolve(value.get("fontFamily"), flat))
            continue
        if found := _color(value):
            result.colors[path.replace(".", "/")] = found
            continue
        which = next((name for name, pattern in _WHICH if pattern.search(f"{kind} {path}")), None)
        if which == "families":
            family(value)
        elif which and (size := _pixels(value)) is not None:
            numbers[which].add(size)
    result.spacing, result.font_sizes, result.radii = (
        sorted(numbers[k]) for k in ("spacing", "font_sizes", "radii")
    )
    result.families = sorted(families)
    if not result.count:
        raise PermanentError(
            "No colours, sizes or fonts were found. Export the tokens as JSON in the Design Tokens, "
            "Style Dictionary or Tokens Studio format."
        )
    return result


def _flatten(node: Any, path: tuple[str, ...], inherited: str, out: dict[str, tuple[str, Any]]) -> None:
    if not isinstance(node, dict):
        return
    kind = node.get("$type") or (node.get("type") if isinstance(node.get("type"), str) else None) or inherited
    for key in ("$value", "value"):
        if key in node:
            out[".".join(path)] = (str(kind), node[key])
            return
    for name, child in node.items():
        if not name.startswith("$"):
            _flatten(child, (*path, name), str(kind), out)


def _resolve(value: Any, flat: dict[str, tuple[str, Any]]) -> Any:
    for _ in range(10):  # an alias can point to an alias, and a broken file can go in circles
        match = _ALIAS.match(value.strip()) if isinstance(value, str) else None
        if not match:
            return value
        path = match[1]
        # Tokens Studio puts tokens in sets ("global") and leaves the set out of the alias.
        value = flat.get(path) or next((v for k, v in flat.items() if k.endswith("." + path)), None)
        value = value[1] if value else None
    return None


def _color(value: Any) -> str | None:
    if isinstance(value, dict) and value.get("colorSpace"):
        if isinstance(value.get("hex"), str):
            return color.parse(value["hex"])
        parts = value.get("components")
        if value["colorSpace"] == "srgb" and isinstance(parts, list) and len(parts) == 3:
            return color.to_hex(*(p if isinstance(p, int | float) else 0 for p in parts))
        return None
    # Without the "#", three digits are far more likely to be a size than a colour.
    return color.parse(value) if isinstance(value, str) and value.strip().startswith(("#", "rgb")) else None


def _pixels(value: Any) -> float | None:
    if isinstance(value, dict):
        value = f"{value.get('value')}{value.get('unit', '')}"
    match = _NUMBER.match(str(value).strip())
    if not match:
        return None
    try:
        return round(float(match[1]) * (16 if match[2] in {"rem", "em"} else 1), 2)
    except ValueError:
        return None
