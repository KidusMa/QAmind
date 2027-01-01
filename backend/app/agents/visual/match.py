"""Which thing on the page is which thing in the design.

Words come first, because they say most. Boxes follow from the words in them, and pictures from their place next to
things that were already found. Every step looks for the best answer as a whole, not for each thing by itself.
"""

import re
from collections.abc import Callable
from difflib import SequenceMatcher
from functools import lru_cache

import numpy as np
from scipy.optimize import linear_sum_assignment

from app.agents.visual.units import Side, Unit

_SMALL = 64


def plain(text: str) -> str:
    """For comparing words: numbers, such as amounts and dates, count as the same."""
    return re.sub(r"\d+(?:[.,:]\d+)*", "0", " ".join(text.casefold().split()))


@lru_cache(maxsize=200_000)
def _alike(first: str, second: str) -> float:
    if first == second:
        return 1
    found = SequenceMatcher(None, first, second, autojunk=False)
    if found.real_quick_ratio() < 0.5 or found.quick_ratio() < 0.5:
        return 0
    return found.ratio()


class Matches:
    def __init__(self, design: Side, page: Side):
        self.design, self.page = design, page
        self.of: dict[Unit, Unit] = {}
        self.back: dict[Unit, Unit] = {}
        # Things that are there, inside of something else: half of a sentence, for example.
        self.covered: set[Unit] = set()
        self._words()
        self._boxes()
        self._other_words()
        self._boxes()  # again: more words are known now
        self._pictures()
        self._parts_of_texts()

    def _assign(
        self, kind: Callable[[Unit], bool], cost: Callable[[Unit, Unit], float], limit: float
    ) -> None:
        mine = [u for u in self.design.units if kind(u) and u not in self.of]
        theirs = [u for u in self.page.units if kind(u) and u not in self.back]
        if not mine or not theirs:
            return
        table = np.array([[min(cost(d, p), 10) for p in theirs] for d in mine])
        for r, c in zip(*linear_sum_assignment(table), strict=True):
            if table[r, c] < limit:
                self.of[mine[r]], self.back[theirs[c]] = theirs[c], mine[r]

    def _shift(self, d: Unit) -> tuple[float, float]:
        """How far the page moved what is nearest in the design. A missing line above moves all that follows."""
        x, y = d.center
        near = min(
            (k for k in self.of if k.kind == "text"),
            key=lambda k: abs(k.center[0] - x) + 2 * abs(k.center[1] - y),
            default=None,
        )
        if near is None:
            return 0, 0
        across = 0 if near.align else self.of[near].center[0] - near.center[0]
        return across, self.of[near].center[1] - near.center[1]

    def _far(self, d: Unit, p: Unit, shift: tuple[float, float]) -> float:
        (dx, dy), (px, py) = d.center, p.center
        if d.align == "LEFT":
            dx, px = d.x, p.x
        elif d.align == "RIGHT":
            dx, px = d.right, p.right
        return abs(dx + shift[0] - px) + abs(dy + shift[1] - py)

    def _words(self) -> None:
        def cost(d: Unit, p: Unit) -> float:
            words = 1 - _alike(plain(d.text), plain(p.text))
            if words >= 0.4:
                return 10
            place = min(1, self._far(d, p, (0, 0)) / (self.design.width + self.design.height))
            style = 0.05 * (abs(d.size - p.size) > 2) + (
                0.05 if d.text.casefold() != p.text.casefold() else 0
            )
            return words + 0.6 * place + style

        self._assign(lambda u: u.kind == "text", cost, 0.6)

    def _boxes(self) -> None:
        held: dict[Unit, set[Unit]] = {}
        for side in (self.design, self.page):
            for u in side.units:
                if u.kind == "text":
                    for home in u.homes():
                        held.setdefault(home, set()).add(u)

        def cost(d: Unit, p: Unit) -> float:
            # Words without a partner say nothing yet. They may be the names of other customers.
            mine = {t for t in held.get(d, ()) if t in self.of}
            theirs = {t for t in held.get(p, ()) if t in self.back}
            size = min(1, (abs(d.w - p.w) + abs(d.h - p.h)) / (d.w + d.h))
            far = self._far(d, p, shifts[d])
            if not mine and not theirs:
                filled = 0 if (d in held) == (p in held) else 0.3
                return 0.1 + filled + 0.3 * size + far / 100
            both = {self.of.get(t) for t in mine} & theirs
            share = len(both) / (len(mine) + len(theirs) - len(both))
            return (1 - share) + 0.3 * size + 0.3 * min(1, far / 400)

        shifts = {u: self._shift(u) for u in self.design.units if u.kind == "box"}
        self._assign(lambda u: u.kind == "box", cost, 0.8)

    def _other_words(self) -> None:
        """Texts that say something else, such as the name of another customer, at the same place in the same style."""

        def cost(d: Unit, p: Unit) -> float:
            home = d.home and self.of.get(d.home)
            if d.home and home is not p.home:
                return 10
            if abs(d.size - p.size) > 1 or abs(d.weight - p.weight) > 100:
                return 10
            return self._far(d, p, shifts[d]) / (60 if home else 24)

        shifts = {u: self._shift(u) for u in self.design.units if u.kind == "text" and u not in self.of}
        self._assign(lambda u: u.kind == "text", cost, 1)

    def _pictures(self) -> None:
        def cost(d: Unit, p: Unit) -> float:
            size = min(1, (abs(d.w - p.w) + abs(d.h - p.h)) / (d.w + d.h + 1))
            return self._far(d, p, shifts[d]) / max(40, (d.w + d.h) / 4) + 0.3 * size

        shifts = {u: self._shift(u) for u in self.design.units if u.kind != "text" and u not in self.of}
        self._assign(lambda u: u.kind == "picture", cost, 1.2)
        # A round button can be a drawing on one side and a box on the other.
        self._assign(lambda u: u.kind != "text" and max(u.w, u.h) <= _SMALL, cost, 0.7)

    def _parts_of_texts(self) -> None:
        def part(small: Unit, large: Unit) -> bool:
            words = plain(small.text)
            near = small.y - 60 < large.bottom and small.bottom + 60 > large.y
            return (
                near
                and len(words) > 1
                and re.search(rf"(?<!\w){re.escape(words)}(?!\w)", plain(large.text)) is not None
            )

        texts = [[u for u in side.units if u.kind == "text"] for side in (self.design, self.page)]
        for own, other, known in ((texts[0], texts[1], self.of), (texts[1], texts[0], self.back)):
            for u in own:
                if u not in known and any(part(u, o) for o in other):
                    self.covered.add(u)
