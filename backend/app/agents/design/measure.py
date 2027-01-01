"""Checks that are calculated from the layers of a Figma file. No model is involved, so they don't guess."""

import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable

from app.agents.design import color
from app.agents.design.schema import Item, Place, Section
from app.agents.design.snapshot import Layer, Screen, Snapshot
from app.agents.design.tokens import Tokens

_MAX_PLACES = 30
_PHONE = 600  # up to this width a design is taken to be for touch
_LOOKS_THE_SAME = 2.5
_INACTIVE = re.compile(r"\b(disabled|inactive)\b", re.I)
_GENERIC = re.compile(
    r"^(frame|group|rectangle|ellipse|vector|instance|component|icon|button|btn|image|union)[\s\d_/-]*(button|btn|icon)?$",
    re.I,
)
_FILLER = re.compile(r"\b(lorem ipsum|dolor sit amet|placeholder text|your text here)\b", re.I)

Spot = tuple[int, Layer, str]  # screen number, layer, note


def measure(design: Snapshot, tokens: Tokens | None) -> tuple[list[Item], list[str], dict[str, int]]:
    """Problems, what could not be checked, and counts for the agent log."""
    screens = list(enumerate(design.screens, 1))
    if not design.has_layers:
        note = "This design is a set of images, so contrast, sizes and spacing are the model's estimates, not measurements."
        return [], [note], {"layers": 0}
    items: list[Item] = []
    notes: list[str] = []
    checked, unknown = _contrast(screens, items)
    if unknown:
        notes.append(
            f"The contrast of {unknown} of {checked + unknown} texts could not be measured, because an image, "
            "a gradient or nothing is behind them. Check those by eye."
        )
    _field_borders(screens, items)
    _targets(screens, items)
    _small_text(screens, items)
    _unnamed_controls(screens, items)
    _focus(design, items)
    _colors(screens, items, tokens)
    _type(screens, items, tokens)
    _spacing(screens, items, tokens)
    _control_shapes(screens, items)
    _detached(screens, items)
    _outside(screens, items)
    _filler(screens, items)
    if tokens is None:
        notes.append(
            "No design system is set for this project, so values were only compared with each other. "
            "Add a tokens file to check them against it."
        )
    return items, notes, {"layers": sum(len(s.layers) for _, s in screens), "texts": checked}


def place(number: int, screen: Screen, layer: Layer, note: str = "") -> Place:
    left, top = max(layer.x, 0), max(layer.y, 0)
    right, bottom = min(layer.x + layer.w, screen.width), min(layer.y + layer.h, screen.height)
    name = layer.text.strip().replace("\n", " ")[:60] if layer.text else layer.name
    box = None
    if right > left and bottom > top:
        w, h = screen.width, screen.height
        box = (left / w, top / h, (right - left) / w, (bottom - top) / h)
    return Place(screen=number, label=f"{name}: {note}" if note else name, box=box)


Screens = list[tuple[int, Screen]]


def _report(items: list[Item], screens: Screens, spots: list[Spot], section: Section, **fields) -> None:
    if not spots:
        return
    by_number = dict(screens)
    places = [place(n, by_number[n], layer, note) for n, layer, note in spots[:_MAX_PLACES]]
    items.append(Item(section=section, measured=True, places=places, place_count=len(spots), **fields))


def _times(count: int, one: str, many: str) -> str:
    return f"1 {one}" if count == 1 else f"{count} {many}"


def _visible(screens: Screens, wanted: Callable[[Layer], object]) -> Iterable[tuple[int, Screen, int, Layer]]:
    for number, screen in screens:
        for index, layer in enumerate(screen.layers):
            if layer.see_through > 0 and layer.w > 0 and layer.h > 0 and wanted(layer):
                yield number, screen, index, layer


def _inactive(screen: Screen, layer: Layer | None) -> bool:
    while layer:
        if _INACTIVE.search(layer.name):
            return True
        layer = screen.layers[layer.parent] if layer.parent is not None else None
    return False


def background(screen: Screen, index: int) -> str | None:
    """The colour behind a layer: everything painted before it that covers it, blended. None if unknown."""
    target = screen.layers[index]
    veils: list[tuple[str, float]] = []
    for below in reversed(screen.layers[:index]):
        if below.type == "TEXT" or not (below.fill or below.picture) or below.see_through == 0:
            continue
        mid_x, mid_y = target.x + target.w / 2, target.y + target.h / 2
        if not (below.x <= mid_x <= below.x + below.w and below.y <= mid_y <= below.y + below.h):
            continue
        if below.picture or below.type == "VECTOR" or below.fill is None:
            return None
        veils.append((below.fill, below.see_through))
        if below.see_through >= 0.999:
            result = below.fill
            for fill, alpha in reversed(veils[:-1]):
                result = color.blend(fill, alpha, result)
            return result
    return None


def _contrast(screens: Screens, items: list[Item]) -> tuple[int, int]:
    failing: dict[tuple[str, str, float], list[Spot]] = defaultdict(list)
    checked = unknown = 0
    for number, screen, index, layer in _visible(screens, lambda x: x.text and x.text.strip()):
        if _inactive(screen, layer):  # WCAG exempts inactive controls
            continue
        behind = background(screen, index)
        if behind is None or layer.fill is None:
            unknown += 1
            continue
        checked += 1
        front = color.blend(layer.fill, layer.see_through, behind)
        size = layer.size or 16
        needed = 3.0 if size >= 24 or (size >= 18.66 and layer.weight >= 700) else 4.5
        if color.contrast(front, behind) < needed:
            failing[(front, behind, needed)].append((number, layer, ""))
    for (front, behind, needed), spots in failing.items():
        ratio = int(color.contrast(front, behind) * 100) / 100  # rounding up could show 4.5 for a failure
        _report(
            items,
            screens,
            spots,
            Section.accessibility,
            title=f"Text contrast is {ratio:g}:1, below {needed:g}:1",
            detail=f"{front} on {behind}, used for {_times(len(spots), 'text', 'texts')}.",
            severity="high" if ratio < needed * 2 / 3 else "medium",
            suggestion=f"Use {_passing(front, behind, needed)}, the closest shade that passes, or change the background.",
            standard="WCAG 2.2, 1.4.3 Contrast (Minimum)",
        )
    return checked, unknown


def _passing(front: str, behind: str, needed: float) -> str:
    """The smallest move towards black or white that reaches the ratio."""
    for step in range(1, 101):
        for end in ("#000000", "#ffffff"):
            candidate = color.blend(end, step / 100, front)
            if color.contrast(candidate, behind) >= needed:
                return candidate
    return "#000000"


def _field_borders(screens: Screens, items: list[Item]) -> None:
    spots: list[Spot] = []
    for number, screen, index, layer in _visible(screens, lambda x: x.field):
        behind = background(screen, index)
        if behind is None or _inactive(screen, layer):
            continue
        # The border or fill can sit on the control or on a shape that fills it.
        parts = [layer] + [
            c for c in screen.layers if c.parent == index and c.w >= layer.w * 0.9 and c.type != "TEXT"
        ]
        if any(p.picture for p in parts):
            continue
        edges = [
            color.blend(e, p.see_through if e == p.fill else 1, behind)
            for p in parts
            for e in (p.stroke, p.fill)
            if e
        ]
        best = max((color.contrast(e, behind) for e in edges), default=1.0)
        if best < 3:
            spots.append((number, layer, f"{int(best * 100) / 100:g}:1"))
    _report(
        items,
        screens,
        spots,
        Section.accessibility,
        title="Input fields are hard to see",
        detail="The border or fill of these fields has less than 3:1 contrast with what surrounds them.",
        severity="medium",
        suggestion="Give the fields a border with at least 3:1 contrast.",
        standard="WCAG 2.2, 1.4.11 Non-text Contrast",
    )


def _targets(screens: Screens, items: list[Item]) -> None:
    tiny: list[Spot] = []
    small: list[Spot] = []
    for number, screen, _, layer in _visible(screens, lambda x: x.control):
        note = f"{layer.w:g} × {layer.h:g} px"
        if min(layer.w, layer.h) < 24:
            tiny.append((number, layer, note))
        elif screen.width <= _PHONE and min(layer.w, layer.h) < 44:
            small.append((number, layer, note))
    _report(
        items,
        screens,
        tiny,
        Section.accessibility,
        title="Controls are smaller than 24 × 24 px",
        detail=f"{_times(len(tiny), 'control is', 'controls are')} below the WCAG minimum, which allows an "
        "exception only when there is enough empty space around the control.",
        severity="high",
        suggestion="Enlarge the area that responds to a tap or click. The visible icon can stay the same size.",
        standard="WCAG 2.2, 2.5.8 Target Size (Minimum)",
    )
    _report(
        items,
        screens,
        small,
        Section.accessibility,
        title="Touch targets are smaller than 44 × 44 px",
        detail=f"{_times(len(small), 'control passes', 'controls pass')} the 24 px minimum but "
        f"{'is' if len(small) == 1 else 'are'} easy to miss with a finger.",
        severity="medium",
        suggestion="Aim for 44 × 44 px on phones. Padding around the visible shape counts.",
        standard="WCAG 2.2, 2.5.5 Target Size (Enhanced)",
    )


def _small_text(screens: Screens, items: list[Item]) -> None:
    spots = [
        (n, layer, f"{layer.size:g} px")
        for n, _, _, layer in _visible(screens, lambda x: x.text and x.size and x.size < 12)
    ]
    _report(
        items,
        screens,
        spots,
        Section.accessibility,
        title="Text is smaller than 12 px",
        detail="WCAG sets no minimum size, but text this small is hard to read for many people.",
        severity="medium",
        suggestion="Use at least 12 px, and 16 px for text people read or type.",
    )


def _descendants(screen: Screen, index: int) -> Iterable[Layer]:
    inside = {index}
    for i in range(index + 1, len(screen.layers)):
        if screen.layers[i].parent not in inside:
            if (screen.layers[i].parent or 0) < index:
                return
            continue
        inside.add(i)
        yield screen.layers[i]


def _unnamed_controls(screens: Screens, items: list[Item]) -> None:
    spots: list[Spot] = [
        (number, layer, "")
        for number, screen, index, layer in _visible(screens, lambda x: x.control)
        if _GENERIC.match(layer.name.strip()) and not any(c.text for c in _descendants(screen, index))
    ]
    _report(
        items,
        screens,
        spots,
        Section.accessibility,
        title="Icon buttons have no name to read out",
        detail="These controls have no text, and their layer names don't say what they do. A developer can't "
        "tell which label a screen reader should announce.",
        severity="medium",
        suggestion="Name each one after its action, such as “Close” or “Add payee”, or add a note with the label.",
        standard="WCAG 2.2, 4.1.2 Name, Role, Value",
    )


def _focus(design: Snapshot, items: list[Item]) -> None:
    shown = any("focus" in v for s in design.component_sets for v in s.values) or any(
        "focus" in f"{x.name} {x.component or ''}".lower() for s in design.screens for x in s.layers
    )
    if shown or not any(x.control for s in design.screens for x in s.layers):
        return
    items.append(
        Item(
            section=Section.accessibility,
            measured=True,
            title="No keyboard focus style is shown",
            detail="No screen or component variant here is named as focused. If it is defined in a separate "
            "library file, this can be ignored.",
            severity="medium",
            suggestion="Add a focused variant to every control, with an outline of at least 3:1 contrast.",
            standard="WCAG 2.2, 2.4.7 Focus Visible",
        )
    )


def _colors(screens: Screens, items: list[Item], tokens: Tokens | None) -> None:
    used: dict[str, list[Spot]] = defaultdict(list)
    shared: Counter[str] = Counter()
    for number, _, _, layer in _visible(screens, lambda x: x.fill and not x.picture):
        used[layer.fill].append((number, layer, layer.fill))  # type: ignore[index,arg-type]
        shared[layer.fill] += layer.styled_fill  # type: ignore[index]

    if tokens and tokens.colors:
        names = {value: name for name, value in reversed(tokens.colors.items())}
        for value, spots in used.items():
            if value in names:
                continue
            nearest = min(names, key=lambda c: color.difference(c, value))
            close = color.difference(nearest, value) < 8
            _report(
                items,
                screens,
                spots,
                Section.consistency,
                title=f"{value} is not in the design system",
                detail=f"Used on {_times(len(spots), 'layer', 'layers')}. The closest token is "
                f"{names[nearest]} ({nearest}).",
                severity="medium" if close or len(spots) > 2 else "low",
                suggestion=f"Use {names[nearest]}."
                if close
                else "Use an existing token, or add this colour.",
            )
        return

    # Without a design system, look for colours that were probably meant to be the same.
    for value, spots in used.items():
        rivals = [
            other
            for other in used
            if other != value
            and color.difference(other, value) < _LOOKS_THE_SAME
            and (shared[other] > 0, len(used[other]), other) > (shared[value] > 0, len(spots), value)
        ]
        if not rivals:
            continue
        main = max(rivals, key=lambda c: (shared[c] > 0, len(used[c])))
        _report(
            items,
            screens,
            spots,
            Section.consistency,
            title=f"{value} is almost the same as {main}",
            detail=f"{value} is on {_times(len(spots), 'layer', 'layers')} and {main} on {len(used[main])}. "
            "People can't tell them apart, so one is probably a mistake.",
            severity="low",
            suggestion=f"Use {main} for both, as a shared style.",
        )


def _type(screens: Screens, items: list[Item], tokens: Tokens | None) -> None:
    texts = [(n, layer) for n, _, _, layer in _visible(screens, lambda x: x.text and x.size)]
    families: dict[str, list[Spot]] = defaultdict(list)
    sizes: dict[float, list[Spot]] = defaultdict(list)
    for number, layer in texts:
        families[layer.font or "Unknown"].append((number, layer, layer.font or ""))
        sizes[layer.size or 0].append((number, layer, f"{layer.size:g} px"))

    if tokens and tokens.families:
        known = {f.lower() for f in tokens.families}
        foreign = [f for f in families if f.lower() not in known]
        fix = f"Use {' or '.join(tokens.families)}."
    else:
        ranked = sorted(families, key=lambda f: -len(families[f]))
        foreign = ranked[2:]
        fix = f"Keep to {' and '.join(ranked[:2])}."
    for family in foreign:
        _report(
            items,
            screens,
            families[family],
            Section.consistency,
            title=f"{family} is an extra typeface",
            detail=f"Used for {_times(len(families[family]), 'text', 'texts')}.",
            severity="medium",
            suggestion=fix,
        )

    if tokens and tokens.font_sizes:
        odd = {s for s in sizes if s not in tokens.font_sizes}
        scale = ", ".join(f"{s:g}" for s in tokens.font_sizes)
        fix = f"Use the sizes of the design system: {scale} px."
        title, detail = "Font sizes are outside the design system", ""
    else:
        # A size used once or twice, right next to one that is used a lot.
        odd = {
            s
            for s in sizes
            if len(sizes[s]) <= 2 and any(0 < abs(s - o) <= 1 and len(sizes[o]) > 2 for o in sizes)
        }
        fix = "Use the common size, as a shared text style."
        title, detail = "Font sizes differ by a pixel", "These sit right next to a size that is used more. "
    spots = [spot for s in sorted(odd) for spot in sizes[s]]
    detail += f"Found: {', '.join(f'{s:g} px' for s in sorted(odd))}."
    _report(
        items, screens, spots, Section.consistency, title=title, detail=detail, severity="low", suggestion=fix
    )


def _spacing(screens: Screens, items: list[Item], tokens: Tokens | None) -> None:
    scale = tokens.spacing if tokens else []
    spots: list[Spot] = []
    odd: Counter[float] = Counter()
    for number, _, _, layer in _visible(screens, lambda x: x.spacing):
        wrong = [v for v in layer.spacing if (v not in scale if scale else v > 2 and v % 4)]
        if wrong:
            odd.update(wrong)
            spots.append((number, layer, ", ".join(f"{v:g} px" for v in wrong)))
    values = ", ".join(f"{v:g}" for v, _ in odd.most_common(8))
    _report(
        items,
        screens,
        spots,
        Section.consistency,
        title="Spacing is off the design system's scale" if scale else "Spacing doesn't follow a 4 px grid",
        detail=f"Padding or gaps of {values} px, on {_times(len(spots), 'layer', 'layers')}.",
        severity="medium" if len(spots) > 5 else "low",
        suggestion=f"Use {', '.join(f'{v:g}' for v in scale[:12])} px."
        if scale
        else "Round to multiples of 4 px.",
    )


def _control_shapes(screens: Screens, items: list[Item]) -> None:
    """Buttons with text, and fields, should each have one height and one corner radius per kind of device."""
    kinds: dict[tuple[str, str], list[tuple[int, Layer]]] = defaultdict(list)
    for number, screen, index, layer in _visible(screens, lambda x: x.control):
        if layer.field:
            kind = "Fields"
        elif re.search(r"\b(button|btn|cta)\b", f"{layer.name} {layer.component or ''}", re.I) and any(
            c.text for c in _descendants(screen, index)
        ):
            kind = "Buttons"
        else:
            continue
        kinds[(kind, "phone" if screen.width <= _PHONE else "desktop")].append((number, layer))
    for (kind, device), found in kinds.items():
        for what, value_of in (("heights", lambda x: x.h), ("corner radii", lambda x: x.radius)):
            counts = Counter(round(value_of(layer)) for _, layer in found)
            usual, times = counts.most_common(1)[0]
            # With two or three deliberate sizes there is no single right value. Report only the stragglers.
            spots = [
                (n, layer, f"{round(value_of(layer))} px")
                for n, layer in found
                if round(value_of(layer)) != usual and counts[round(value_of(layer))] <= times / 3
            ]
            _report(
                items,
                screens,
                spots,
                Section.consistency,
                title=f"{kind} have different {what}",
                detail=f"On {device} screens most are {usual} px, but {_times(len(spots), 'is', 'are')} not.",
                severity="medium",
                suggestion=f"Use {usual} px, or a named size variant of the component.",
            )


def _detached(screens: Screens, items: list[Item]) -> None:
    """Something named like a component that is a loose copy instead."""
    components = {
        re.split(r"[/=,]", x.component)[0].strip().lower()
        for _, s in screens
        for x in s.layers
        if x.component
    } - {""}
    spots: list[Spot] = [
        (n, layer, "")
        for n, _, _, layer in _visible(screens, lambda x: x.control and x.type != "INSTANCE")
        if any(re.match(rf"{re.escape(c)}\b", layer.name.strip().lower()) for c in components)
    ]
    _report(
        items,
        screens,
        spots,
        Section.consistency,
        title="Copies are not linked to their component",
        detail="These are named like a component used elsewhere in the design, but they are not instances of "
        "it, so they won't follow when it changes.",
        severity="medium",
        suggestion="Replace them with instances of the component.",
    )


def _outside(screens: Screens, items: list[Item]) -> None:
    spots: list[Spot] = [
        (n, layer, f"{layer.x + layer.w - screen.width:.0f} px past the edge")
        for n, screen, _, layer in _visible(screens, lambda x: x.text)
        if layer.x < screen.width and layer.x + layer.w > screen.width + 2 and layer.x >= 0
    ]
    _report(
        items,
        screens,
        spots,
        Section.layout,
        title="Text runs past the right edge",
        detail="It is cut off unless the area scrolls sideways.",
        severity="medium",
        suggestion="Let the text wrap or shorten it, or show that the area scrolls.",
    )


def _filler(screens: Screens, items: list[Item]) -> None:
    spots: list[Spot] = [
        (n, layer, "") for n, _, _, layer in _visible(screens, lambda x: x.text and _FILLER.search(x.text))
    ]
    _report(
        items,
        screens,
        spots,
        Section.layout,
        title="Filler text is still in the design",
        detail="Real text is often longer, and developers copy what they see.",
        severity="medium",
        suggestion="Replace it with the final wording.",
    )
