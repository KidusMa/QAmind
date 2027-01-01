"""Measure what is different between a design and the page that was built from it, one finding for each cause.

No AI model is involved, so the same page always gives the same answer. Positions are never compared with the edge of
the screen when something nearer is known: one wrong gap moves everything below it, and that is one mistake.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field

from app.agents.design.color import difference
from app.agents.design.snapshot import Screen
from app.agents.findings import ORDER, Severity
from app.agents.visual.match import Matches, plain
from app.agents.visual.schema import LIMITS, Category, Difference, ScreenResult, Spot, VisualReport
from app.agents.visual.units import PageCapture, Unit, of_design, of_page

_CONTROL_HEIGHT = 80


@dataclass
class Compared:
    number: int
    design: Screen
    page: PageCapture


@dataclass
class _Found:
    """One difference of one thing on one screen. The same ones become one finding."""

    category: Category
    severity: Severity
    title: str  # with {} where the name of the thing goes
    label: str
    expected: str
    actual: str
    advice: str
    spot: Spot
    per_label: bool = False  # the things have to be the same too, not only the difference
    labels: list[str] = field(default_factory=list)


def px(value: float) -> str:
    rounded = round(value, 1)
    return f"{rounded:g} px"


def _short(text: str) -> str:
    return text if len(text) <= 60 else text[:57].rstrip() + "…"


def label(u: Unit, units: list[Unit]) -> str:
    if u.kind == "text":
        return f"“{_short(u.text)}”"
    words = [t.text for t in units if t.kind == "text" and u in t.homes()]
    kind = "picture" if u.kind == "picture" else "box"
    if len(words) == 1:
        return f"the box of “{_short(words[0])}”"
    return f"the {kind} “{_short(u.name)}”" if u.name else f"a {kind}"


def compare(compared: list[Compared], check_words: bool = True) -> VisualReport:
    found: list[_Found] = []
    screens: list[ScreenResult] = []
    notes: list[str] = []
    for n, c in enumerate(compared):
        one = _Screen(n, c, check_words)
        found += one.differences()
        screens.append(one.result())
        texts = [x for x in c.design.layers if x.type == "TEXT"]
        if texts and not any(x.line for x in texts):
            notes.append(
                "This design was imported before QAMind kept line heights and letter spacing, so they were not compared. "
                "Import it again to include them."
            )
        if c.page.height >= 8000:
            notes.append("Only the first 8000 px of the page were compared.")
    if not check_words:
        notes.append("What the texts say was not compared, because the page shows sample data.")
    findings = _as_findings(found, [s.name for s in screens])
    counts = {s: k for s in ORDER if (k := sum(f.severity == s for f in findings))}
    failed = any(f.severity in ("critical", "high", "medium") for f in findings)
    return VisualReport(
        summary=_summary(findings, screens),
        verdict="failed" if failed else "passed",
        counts=counts,
        screens=screens,
        findings=findings,
        notes=list(dict.fromkeys(notes)),
    )


def _summary(findings: list[Difference], screens: list[ScreenResult]) -> str:
    things, there = sum(s.things for s in screens), sum(s.found for s in screens)
    where = f"{len(screens)} {'size' if len(screens) == 1 else 'sizes'}"
    known = f"{there} of the {things} texts, boxes and pictures in the design are on the page, compared at {where}."
    if not findings:
        return f"The page matches the design. {known}"
    most: dict[str, int] = {}
    for f in findings:
        most[f.category] = most.get(f.category, 0) + 1
    top = ", ".join(f"{n} {_CATEGORIES[c]}" for c, n in sorted(most.items(), key=lambda i: -i[1])[:4])
    return f"{len(findings)} {'difference' if len(findings) == 1 else 'differences'}: {top}. {known}"


_CATEGORIES = {
    "missing": "missing", "extra": "not in the design", "text": "in wording", "typography": "in typography",
    "color": "in colour", "size": "in size", "spacing": "in spacing", "alignment": "in alignment",
    "shape": "in shape", "layout": "in layout",
}  # fmt: skip


def _as_findings(found: list[_Found], names: list[str]) -> list[Difference]:
    groups: dict[tuple, list[_Found]] = {}
    for f in found:
        key = (f.category, f.title, f.expected, f.actual, f.label if f.per_label else "")
        groups.setdefault(key, []).append(f)
    findings, seen = [], set()
    for group in groups.values():
        first = group[0]
        labels = list(dict.fromkeys(f.label for f in group))
        who = labels[0] + (f" and {len(labels) - 1} more" if len(labels) > 1 else "")
        title = first.title.replace("{}", who)
        title = title[0].upper() + title[1:]
        at = list(dict.fromkeys(names[f.spot.screen] for f in group))
        place = " and ".join(at) if len(at) < 3 else "; ".join(at)
        number, name = 1, title
        while (name, place) in seen:  # two buttons with the same words, for example
            number += 1
            name = f"{title} ({number})"
        seen.add((name, place))
        detail = f"In the design: {first.expected}. On the page: {first.actual}."
        if len(labels) > 1:
            detail += (
                f" This is the same for {', '.join(labels[:8])}{' and others' if len(labels) > 8 else ''}."
            )
        findings.append(
            Difference(
                title=name, detail=detail, severity=min((f.severity for f in group), key=ORDER.index),
                category=first.category, place=place, recommendation=first.advice, expected=first.expected,
                actual=first.actual, spots=[f.spot for f in group][:50], count=len(group),
            )
        )  # fmt: skip

    def order(f: Difference) -> tuple:
        s = f.spots[0]
        return ORDER.index(f.severity), s.screen, (s.page or s.design or [0, 0])[1]

    return sorted(findings, key=order)


class _Screen:
    def __init__(self, position: int, compared: Compared, check_words: bool):
        self.position, self.compared, self.check_words = position, compared, check_words
        self.design, self.page = of_design(compared.design), of_page(compared.page)
        self.m = Matches(self.design, self.page)
        self.of = self.m.of
        self.children: dict[Unit | None, list[Unit]] = {}
        for u in self.design.units:
            self.children.setdefault(u.home, []).append(u)
        self.gone = [u for u in self.design.units if u not in self.of and u not in self.m.covered]
        self.new = [u for u in self.page.units if u not in self.m.back and u not in self.m.covered]
        self.misplaced: set[Unit] = set()

    def result(self) -> ScreenResult:
        d, p = self.compared.design, self.compared.page
        return ScreenResult(
            number=self.compared.number, name=d.name, width=d.width, height=d.height, image=d.image,
            page_height=p.height, url=p.url, things=len(self.design.units),
            found=len(self.design.units) - len(self.gone),
        )  # fmt: skip

    def differences(self) -> list[_Found]:
        out = [*self._whole(), *self._presence()]
        for d, p in self.of.items():
            out += self._text(d, p) if d.kind == "text" and p.kind == "text" else self._shape(d, p)
        return out + list(self._across()) + list(self._down())

    def _add(
        self, category: Category, severity: Severity, title: str, d: Unit | None, p: Unit | None, expected: str,
        actual: str, advice: str, per_label: bool = False,
    ) -> _Found:  # fmt: skip
        spot = Spot(screen=self.position, design=d and d.box, page=p and p.box)
        name = label(d, self.design.units) if d else label(p, self.page.units) if p else ""
        return _Found(category, severity, title, name, expected, actual, advice, spot, per_label)

    # --- The page as a whole ------------------------------------------------------------------------------

    def _whole(self) -> Iterator[_Found]:
        page = self.compared.page
        if page.wide > page.width + 1:
            widest = max(
                (u for u in self.page.units if u.right > page.width + 1), key=lambda u: u.right, default=None
            )
            yield self._add(
                "layout", "high", "The page scrolls sideways", None, widest, f"everything fits in {px(page.width)}",
                f"the content is {px(page.wide)} wide",
                "Find what is wider than the screen and let it shrink, for example with max-width: 100%.",
            )  # fmt: skip
        if page.moved > LIMITS["moved"]:
            yield self._add(
                "layout", "medium", "Content jumps while the page appears", None, None, "nothing moves",
                f"something moved by {px(page.moved)}",
                "Keep room for what loads late, such as pictures, fonts and notices.",
            )  # fmt: skip
        if difference(self.design.fill, self.page.fill) > LIMITS["color"]:
            yield self._add(
                "color", "medium", "The page has another background colour", None, None, self.design.fill,
                self.page.fill, f"Set the background of the page to {self.design.fill}.",
            )  # fmt: skip

    def _presence(self) -> Iterator[_Found]:
        gone, new = set(self.gone), set(self.new)
        for d in self.gone:
            if any(h in gone and self._empty(h, gone) for h in d.homes()):
                continue  # the box around it is missing with all that is in it, and that is said once
            holds = self._inside(d)
            if d.kind == "box" and any(k not in gone for k in holds):
                yield self._add(
                    "missing", "medium", "{} is missing around its content", d, None, "a box in another colour or with a border",
                    "its content without the box", "Add the background, border and corners of this box.", True,
                )  # fmt: skip
                continue
            name = label(d, self.design.units)
            severity: Severity = "medium" if d.kind == "picture" else "high"
            yield self._add(
                "missing", severity, "{} is missing", d, None, name, "nothing",
                "Add it to the page, or remove it from the design if it is no longer wanted.", True,
            )  # fmt: skip
        for p in self.new:
            if any(h in new for h in p.homes()) and p.kind != "box":
                continue
            inside = [u for u in self.page.units if p in u.homes()]
            around = p.kind == "box" and any(u not in new for u in inside)
            if p.kind == "box" and any(h in new for h in p.homes()):
                continue
            yield self._add(
                "extra", "low" if around or p.kind == "picture" else "medium",
                "{} is not in the design", None, p, "nothing" if not around else "no box here",
                label(p, self.page.units), "Remove it from the page, or add it to the design.", True,
            )  # fmt: skip

    def _inside(self, box: Unit) -> list[Unit]:
        return [u for u in self.design.units if box in u.homes()]

    def _empty(self, box: Unit, gone: set[Unit]) -> bool:
        return all(u in gone for u in self._inside(box))

    # --- One thing by itself ------------------------------------------------------------------------------

    def _text(self, d: Unit, p: Unit) -> Iterator[_Found]:
        if self.check_words and d.text.casefold() != p.text.casefold() and not self._split(d, p):
            if plain(d.text) == plain(p.text):
                yield self._add(
                    "text", "low", "{} shows another number", d, p, f"“{_short(d.text)}”", f"“{_short(p.text)}”",
                    "Check that this is only sample data.", True,
                )  # fmt: skip
            else:
                yield self._add(
                    "text", "high", "{} says something else", d, p, f"“{_short(d.text)}”", f"“{_short(p.text)}”",
                    "Use the words of the design, or update the design.", True,
                )  # fmt: skip
        styled = False
        if d.font and not _same_font(d.font, p.font):
            styled = True
            if _same_font(d.font, p.wanted):
                advice = f"The style asks for {d.font}, but the browser didn't get it. Check that the font file loads."
            else:
                advice = f"Set font-family to {d.font}, and load its font file."
            yield self._add("typography", "medium", "{} uses another font", d, p, d.font, p.font, advice)
        if d.size and abs(d.size - p.size) > LIMITS["font_size"]:
            styled = True
            worse = abs(d.size - p.size) > 0.25 * d.size
            yield self._add(
                "typography", "high" if worse else "medium", "{} has another text size", d, p, px(d.size),
                px(p.size), f"Set font-size to {px(d.size)}.",
            )  # fmt: skip
        if abs(d.weight - p.weight) > LIMITS["weight"]:
            styled = True
            yield self._add(
                "typography", "low" if abs(d.weight - p.weight) <= 200 else "medium", "{} has another weight", d, p,
                str(d.weight), str(p.weight), f"Set font-weight to {d.weight}.",
            )  # fmt: skip
        if d.line and p.line and abs(d.line - p.line) > LIMITS["line_height"]:
            yield self._add(
                "typography", "low", "{} has another line height", d, p, px(d.line), px(p.line),
                f"Set line-height to {px(d.line)}.",
            )  # fmt: skip
        if d.tracking is not None and p.tracking is not None:
            if abs(d.tracking - p.tracking) > LIMITS["letter_spacing"]:
                yield self._add(
                    "typography", "low", "{} has another letter spacing", d, p, px(d.tracking), px(p.tracking),
                    f"Set letter-spacing to {px(d.tracking)}.",
                )  # fmt: skip
        if d.lines and d.lines != p.lines and not styled and d.text.casefold() == p.text.casefold():
            yield self._add(
                "layout", "medium", "{} breaks into other lines", d, p, _lines(d.lines), _lines(p.lines),
                "Give the text the width it has in the design.",
            )  # fmt: skip
        yield from self._color(d, p, "colour", d.color, p.color, "color")

    def _split(self, d: Unit, p: Unit) -> bool:
        """One side has as one text what the other side has as two."""
        for long, short, side in ((p, d, self.design), (d, p, self.page)):
            whole, part = plain(long.text), plain(short.text)
            if part in whole and part != whole:
                rest = " ".join(whole.replace(part, " ", 1).split())
                others = [plain(u.text) for u in side.units if u.kind == "text" and u is not short]
                if len(rest) > 1 and any(rest == o or o in rest for o in others if len(o) > 1):
                    return True
        return False

    def _color(
        self, d: Unit, p: Unit, what: str, want: str | None, have: str | None, style: str
    ) -> Iterator[_Found]:
        if want and have and (gap := difference(want, have)) > LIMITS["color"]:
            yield self._add(
                "color", "medium" if gap > 6 else "low", f"{{}} has another {what}", d, p, want, have,
                f"Set {style} to {want}.",
            )  # fmt: skip

    def _shape(self, d: Unit, p: Unit) -> Iterator[_Found]:
        if d.kind == "picture" or p.kind == "picture":
            low, high = (d.w, d.h), d.outer or (d.w, d.h)
            for side, least, most, have in (
                ("width", low[0], high[0], p.w),
                ("height", low[1], high[1], p.h),
            ):
                slack = max(LIMITS["size"], LIMITS["size_share"] * most)
                if have < least - slack or have > most + slack:
                    yield self._add(
                        "size", "medium", f"{{}} has another {side}", d, p, px(most), px(have),
                        f"Set {side} to {px(most)}.",
                    )  # fmt: skip
            return
        # What is in a card decides how high it is, so a wrong height there has a cause that is reported by itself.
        sides = [("width", d.w, p.w)]
        if self._is_control(d):
            sides.append(("height", d.h, p.h))
        for side, want, have in sides:
            if abs(want - have) > max(LIMITS["size"], LIMITS["size_share"] * want):
                yield self._add(
                    "size", "high" if abs(want - have) > 0.25 * want else "medium", f"{{}} has another {side}", d, p,
                    px(want), px(have), f"Set {side} to {px(want)}" + (
                        ", or let it follow the space around it." if side == "width" else "."
                    ),
                )  # fmt: skip
        if abs(d.radius - p.radius) > LIMITS["radius"] and abs(d.radius - p.radius) > 0.05 * d.radius:
            yield self._add(
                "shape", "low", "{} has other corners", d, p, f"a radius of {px(d.radius)}",
                f"a radius of {px(p.radius)}", f"Set border-radius to {px(d.radius)}.",
            )  # fmt: skip
        if bool(d.stroke) != bool(p.stroke):
            yield self._add(
                "shape", "low", "{} has another border", d, p, f"a border in {d.stroke}" if d.stroke else "no border",
                f"a border in {p.stroke}" if p.stroke else "no border",
                f"Add a border in {d.stroke}." if d.stroke else "Remove the border.",
            )  # fmt: skip
        yield from self._color(d, p, "border colour", d.stroke, p.stroke, "border-color")
        yield from self._color(d, p, "colour", d.color, p.color, "background-color")

    def _is_control(self, d: Unit) -> bool:
        return d.h <= _CONTROL_HEIGHT and sum(u.kind == "text" for u in self._inside(d)) <= 1

    # --- Where things are ---------------------------------------------------------------------------------

    def _edges(self, d: Unit) -> dict[str, float]:
        """How far each edge is off, counted from the box around it. Only the edges that the design really tells."""
        p, home = self.of[d], d.home
        x, right, there_x, there_right = 0.0, self.design.width, 0.0, self.page.width
        if home and home in self.of:
            there = self.of[home]
            x, right, there_x, there_right = home.x, home.right, there.x, there.right
        off = {
            "left": (p.x - there_x) - (d.x - x),
            "right": (there_right - p.right) - (right - d.right),
            "center": (p.x + p.w / 2 - (there_x + there_right) / 2) - (d.x + d.w / 2 - (x + right) / 2),
        }
        known = {"LEFT": "left", "RIGHT": "right", "CENTER": "center"}.get(d.align)
        return {known: off[known]} if known else off

    def _across(self) -> Iterator[_Found]:
        slack = LIMITS["position"]
        fits: dict[Unit, bool] = {}
        for d, p in self.of.items():
            off = {k: abs(v) for k, v in self._edges(d).items()}
            fits[d] = min(off.values()) <= slack
            same = abs(d.w - p.w) <= max(LIMITS["size"], LIMITS["size_share"] * d.w)
            if d.kind == "box" and same and off["left"] > slack + 0.5 and off["left"] > 2 * off["right"] + 1:
                fits[d] = False  # indented on one side only, by less than counts as another width
        for d, p in self.of.items():
            if fits[d] or (d.home and d.home not in self.of):
                continue
            if (
                d.kind == "picture"
                and d.outer
                and min(map(abs, self._edges(d).values())) <= max(slack, (d.outer[0] - d.w) / 2 + slack)
            ):
                continue  # the design has room around the drawing, and the page may count it in
            if self._excused(d, p, fits):
                continue
            off = self._edges(d)
            side = "left" if "left" in off else next(iter(off))
            want, have = (
                self._distance(d, d.home, side, self.design.width),
                self._distance(p, self.of[d.home] if d.home else None, side, self.page.width),
            )
            of = label(d.home, self.design.units) if d.home else "the screen"
            whole = {"left": "from the left", "right": "from the right", "center": "from the middle"}[side]
            yield self._add(
                "alignment", "medium", "{} is out of line", d, p, f"{px(want)} {whole} of {of}", px(have),
                "Check the padding, margin and alignment of the container.",
            )  # fmt: skip

    @staticmethod
    def _distance(u: Unit, home: Unit | None, side: str, width: float) -> float:
        x, right = (home.x, home.right) if home else (0.0, width)
        return {"left": u.x - x, "right": right - u.right, "center": u.x + u.w / 2 - (x + right) / 2}[side]

    def _excused(self, d: Unit, p: Unit, fits: dict[Unit, bool]) -> bool:
        """The gap to its neighbour is right, so what is wrong is the neighbour's place or width."""
        row = [
            u
            for u in self.children.get(d.home, [])
            if u is not d and u in self.of and min(u.bottom, d.bottom) > max(u.y, d.y)
        ]
        slack = LIMITS["position"]
        before = max((u for u in row if u.right <= d.x + 1), key=lambda u: u.right, default=None)
        if before and before.align in ("", "RIGHT") and d.align in ("", "LEFT"):
            if abs((p.x - self.of[before].right) - (d.x - before.right)) <= slack:
                return True
        after = min((u for u in row if u.x >= d.right - 1), key=lambda u: u.x, default=None)
        if after and after.align in ("", "LEFT") and d.align in ("", "RIGHT") and fits[after]:
            return abs((self.of[after].x - p.right) - (after.x - d.right)) <= slack
        return False

    def _down(self) -> Iterator[_Found]:
        slack = LIMITS["position"]
        order = sorted(self.of, key=lambda u: u.y)
        for d in order:
            p, home = self.of[d], d.home
            if home and home not in self.of:
                continue
            level = [u for u in order if u is not d and u.home is home]
            above = [u for u in level if u.bottom <= d.y + 1 and u.x < d.right and d.x < u.right]
            severity: Severity
            if above:
                a = max(above, key=lambda u: u.bottom)
                b = self.of[a]
                want, have = d.y - a.bottom, p.y - b.bottom
                if abs(want - have) <= slack or self._between(a, d, b, p) or self._pinned(d, p, want):
                    continue
                severity = "medium" if abs(want - have) > 6 else "low"
                yield self._add(
                    "spacing", severity, "The space above {} is different", d, p, px(want), px(have),
                    f"Set the gap to {px(want)}.",
                )  # fmt: skip
                self.misplaced.add(d)
            elif home and self._is_control(home):
                want, have = d.center[1] - home.center[1], p.center[1] - self.of[home].center[1]
                room = (d.outer[1] - d.h) / 2 if d.outer else 0
                if abs(want - have) > slack + room:
                    yield self._add(
                        "alignment", "low", "{} sits higher or lower than in the design", d, p,
                        f"{px(want)} from the middle of its box", px(have), "Check the padding and alignment of the box.",
                    )  # fmt: skip
            elif d.kind != "picture":
                there = self.of[home] if home else None
                want = d.y - (home.y if home else self.design.top)
                have = p.y - (there.y if there else 0)
                extra = any(u.home is there and u.bottom <= p.y + 1 for u in self.new)
                lost = any(u.home is home and u.bottom <= d.y + 1 for u in self.gone)
                if (
                    abs(want - have) <= slack
                    or extra
                    or lost
                    or self._pinned(d, p, want)
                    or self._centered(d, p)
                ):
                    continue
                where = f"the top of {label(home, self.design.units) if home else 'the screen'}"
                yield self._add(
                    "spacing", "medium" if abs(want - have) > 6 else "low", "The space above {} is different", d, p,
                    f"{px(want)} from {where}", px(have), f"Set the space at the top to {px(want)}.",
                )  # fmt: skip
        yield from self._bottoms()

    def _bottoms(self) -> Iterator[_Found]:
        """The room below the last thing in a card."""
        for home, inside in self.children.items():
            if home is None or home not in self.of or self._is_control(home) or home.kind != "box":
                continue
            there = self.of[home]
            if any(u not in self.of for u in inside) or any(u.home is there for u in self.new):
                continue
            last = max(inside, key=lambda u: u.bottom)
            want = home.bottom - last.bottom
            have = there.bottom - max(self.of[u].bottom for u in inside)
            if (
                abs(want - have) > LIMITS["position"] + 1
                and last not in self.misplaced
                and home.bottom < self.design.height
            ):
                yield self._add(
                    "spacing", "medium" if abs(want - have) > 6 else "low", "The space at the bottom of {} is different",
                    home, there, px(want), px(have), f"Set the padding at the bottom to {px(want)}.",
                )  # fmt: skip

    def _between(self, a: Unit, d: Unit, b: Unit, p: Unit) -> bool:
        """Something is missing or was added in this gap, which explains its height."""
        extra = any(b.bottom - 1 <= u.y and u.bottom <= p.y + 1 for u in self.new)
        return extra or any(a.bottom - 1 <= u.y and u.bottom <= d.y + 1 for u in self.gone)

    def _pinned(self, d: Unit, p: Unit, gap: float) -> bool:
        """At the bottom of the screen, whatever is above it."""
        below = (self.design.height - d.bottom) - (self.page.height - p.bottom)
        return gap > 40 and abs(below) <= LIMITS["position"]

    def _centered(self, d: Unit, p: Unit) -> bool:
        """In a row, things of another height share their middle, not their top."""
        row = [u for u in self.of if u is not d and u.home is d.home and u.y < d.center[1] < u.bottom]
        return any(
            abs((p.center[1] - self.of[u].center[1]) - (d.center[1] - u.center[1])) <= LIMITS["position"]
            and abs(d.h - p.h) > LIMITS["position"]
            for u in row
        )


def _same_font(design: str, page: str) -> bool:
    mine, theirs = ("".join(f.casefold().split()) for f in (design, page))
    return bool(theirs) and (mine.startswith(theirs) or theirs.startswith(mine))


def _lines(count: int) -> str:
    return f"{count} line{'' if count == 1 else 's'}"
