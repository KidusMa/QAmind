"""Split a long document along its own structure, into parts that can be read one at a time.

The text is only ever cut, never changed: the parts cover all of it, in order, without gaps or repeats. Cuts are
tried from best to worst: between sections, between subsections, between paragraphs, tables and lists, inside those
at rows, items or sentences, and only then between words. Each part also gets a short context, which says where in
the document it belongs, because it has to make sense on its own.
"""

import re
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cached_property
from itertools import pairwise

from pydantic import BaseModel, Field

LIMIT = 40_000  # a longer document is split, and every part stays below this
_MARGIN = 0.9625  # aim for at most 38,500 of 40,000
_CONTEXT = 800  # the most characters of context in front of a part
_WHOLE_FILE = {
    "json",
    "yaml",
    "yml",
}  # one structure from start to end, in which "#" and "1." mean something else


class Part(BaseModel):
    chunk_id: str
    document_name: str
    main_title: str
    section_title: str
    subsection_title: str | None
    character_count: int = Field(description="Of the context and the text together.")
    number: int
    total: int
    sequence: str = Field(description="Such as “3 of 12”.")
    headings: list[str] = Field(description="Every heading in this part, in order.")
    start: int = Field(description="Where this part starts in the text of the document.")
    end: int
    context: str


def content(part: Part, text: str) -> str:
    """A part as it can be read on its own: its context, then its piece of the document."""
    return f"{part.context}\n\n{text[part.start : part.end].strip()}"


@dataclass
class _Line:
    start: int
    end: int
    text: str


@dataclass
class _Heading:
    start: int
    rank: int  # lower is higher up. Only comparisons matter.
    title: str


@dataclass
class _Block:
    start: int
    end: int
    kind: str  # heading, table, list, code, figure, caption or text


# --- Finding headings -------------------------------------------------------------------------------------

_MARKDOWN = re.compile(r" {0,3}(#{1,9})[ \t]+(\S.*?)(?:\s+#+)?\s*$")
_NAMED = re.compile(
    r"((?i:volume|book|part|chapter|module|unit|appendix|annex|article|section))\s+"
    r"(\d{1,3}(?:\.\d{1,3})*|[IVXLC]+|[A-Z]|(?i:one|two|three|four|five|six|seven|eight|nine|ten))"
    r"(?![\w.]*\w)\s*([:.)\u2013\u2014-]*)\s*(.*)$"
)
_NAMED_RANKS = {"volume": 11, "book": 11, "part": 12, "article": 25}  # the others are 20
_NUMBERED = re.compile(r"(\d{1,3}(?:\.\d{1,3})*)(\.?)\s+(\S.*)$")
_ROMAN = re.compile(r"([IVX]+)\.\s+(\S.*)$")
_BOLD = re.compile(r"(\*\*|__)(?!\s)(.+?)\1\s*:?$")
_CONTENTS_LINE = re.compile(r"(?:\.\s?){4,}\s*\d*$|\u2026+\s*\d+$|\t\d+$")
_PAGE_NUMBER = re.compile(r"\s+\d{1,4}$")
_MID_SENTENCE = re.compile(
    r"(?:,|\b(?:a|an|and|as|by|for|from|in|into|of|on|or|see|than|the|to|under|with))$", re.I
)
_MANY = 3


@dataclass
class _Candidate:
    line: int  # its position among the lines that aren't blank
    heading: _Heading
    kind: str
    numbers: tuple[int, ...] = ()

    @property
    def key(self) -> str:
        return _PAGE_NUMBER.sub("", " ".join(self.heading.title.split())).casefold()


def _is_title(text: str, most: int = 120) -> bool:
    first = next((c for c in text if c.isalnum()), "")
    return bool(first) and len(text) <= most and not first.islower() and text[-1] not in ".;,!"


def _candidate(position: int, line: _Line, before: str, after: str) -> _Candidate | None:
    """What a line that isn't Markdown looks like, by its wording alone."""
    text = line.text.strip()
    bold = _BOLD.match(text)
    if bold:
        text = bold.group(2).strip()
    if len(text) > 160 or _CONTENTS_LINE.search(text) or (before and _MID_SENTENCE.search(before)):
        return None

    def found(kind: str, rank: int, numbers: tuple[int, ...] = ()) -> _Candidate:
        return _Candidate(position, _Heading(line.start, rank, text.rstrip(": ")), kind, numbers)

    if m := _NAMED.match(text):
        name, number, separator, rest = m.groups()
        name = name.lower()
        if (not rest and text[-1] not in ".,;") or (
            rest and _is_title(rest) and (separator or len(rest) <= 80)
        ):
            digits = tuple(int(n) for n in number.split(".")) if number[0].isdigit() else ()
            rank = 30 + max(len(digits), 1) if name == "section" else _NAMED_RANKS.get(name, 20)
            return found(name, rank, digits)
    if m := _NUMBERED.match(text):
        numbers = tuple(int(n) for n in m.group(1).split("."))
        title = m.group(3)
        plain = len(numbers) > 1 or (title[-1] != ":" and not title[0].isdigit())
        if plain and _is_title(title, 120 if m.group(2) or len(numbers) > 1 else 80):
            return found("number", 30 + len(numbers), numbers)
    if (m := _ROMAN.match(text)) and _is_title(m.group(2)):
        return found("roman", 22)
    if not after or not _is_title(text, 100):
        return None
    apart = not before or before[-1] in ".!?:"
    letters = [c for c in text if c.isalpha()]
    if apart and len(letters) >= 4 and all(c.isupper() for c in letters) and "|" not in text:
        return found("capitals", 45)
    return found("bold", 50) if bold and apart else None


def _drop_lists(candidates: list[_Candidate]) -> list[_Candidate]:
    """Leave out tables of contents and numbered lists: lines that look like headings with nothing between them."""
    runs: list[list[_Candidate]] = []
    cut_short: set[int] = (
        set()
    )  # runs that end because the numbers start again: the contents, then the document
    for c in candidates:
        run = runs[-1] if runs else []
        follows = bool(run) and c.line == run[-1].line + 1
        starts_over = any(
            c.key == r.key or (c.kind == r.kind and c.numbers and c.numbers <= r.numbers) for r in run
        )
        if follows and not starts_over:
            run.append(c)
            continue
        if follows:
            cut_short.add(len(runs) - 1)
        runs.append([c])
    kept: list[_Candidate] = []
    for n, run in enumerate(runs):
        if all(b.heading.rank > a.heading.rank for a, b in pairwise(run)):
            kept += run
        elif n not in cut_short and run[-1].kind != run[-2].kind:
            kept.append(run[-1])  # a chapter that starts right after a list
    return kept


def _in_sequence(candidates: list[_Candidate]) -> Iterator[_Candidate]:
    """Leave out the steps of a list with text between them, and titles repeated at the top of each page."""
    repeated = Counter(c.key for c in candidates)
    open_headings: dict[int, str] = {}
    last: int | None = None  # the last “3.” that is a heading
    skipped: int | None = None  # the last one that isn't
    several = any(len(c.numbers) > 1 for c in candidates)
    for c in candidates:
        if c.kind in ("capitals", "bold") and repeated[c.key] >= _MANY:
            continue
        if open_headings.get(c.heading.rank) == c.key:
            continue
        if c.kind == "number" and len(c.numbers) == 1:
            n = c.numbers[0]
            continues_list = skipped is not None and n == skipped + 1
            if continues_list or (n <= last if last is not None else n > 1 and not several):
                skipped = n
                continue
            last, skipped = n, None
        elif c.kind != "number" and c.heading.rank < 31:
            last = skipped = None  # numbers start again in the next chapter
        open_headings = {r: k for r, k in open_headings.items() if r < c.heading.rank}
        open_headings[c.heading.rank] = c.key
        yield c


# --- Finding blocks ---------------------------------------------------------------------------------------

_FENCE = re.compile(r"\s{0,3}(`{3,}|~{3,})")
_ELEMENT = re.compile(r"\s*<(table|pre|figure|svg)\b", re.I)
_ITEM = re.compile(r"\s*(?:[-*+\u2022\u25cf\u25aa\u25e6\u2023\u2013]|\(?\d{1,3}[.)]|\(?[a-zA-Z][.)])\s+\S")
_IMAGE = re.compile(r"\s*(?:!\[[^\]]*\]\([^)]*\)|<img\b[^>]*>)\s*$")
_CAPTION = re.compile(
    r"\W{0,2}(?:figure|fig\.|table|listing|diagram|chart|image|exhibit)\s+[\dA-Z][\w.-]*\b", re.I
)
_DRAWING = re.compile("[\u2500-\u257f\u2580-\u259f\u25b2-\u25c4]")
_COLUMNS = re.compile(r"\S(?:\t+| {3,})(?=\S)")


def _kind(line: str) -> str:
    if line.lstrip().startswith("|") or " | " in line:
        return "table"
    if _IMAGE.match(line) or _DRAWING.search(line):
        return "figure"
    if len(line) <= 250 and _CAPTION.match(line):
        return "caption"
    if _ITEM.match(line):
        return "list"
    if len(_COLUMNS.findall(line)) >= 2:
        return "table"
    return "text"


# --- Splitting --------------------------------------------------------------------------------------------

# A full stop in a Latin script needs a following capital. The Ethiopic, Devanagari and Chinese ones speak for themselves.
_SENTENCE = re.compile(
    r"[.!?\u2026\u061f\u06d4][\"'\u201d\u2019)\]]*\s+(?=[\"'\u201c\u2018(\[]?[^\W_])|[\u1362\u1367\u1368\u0964\u3002\uff01\uff1f]\s*"
)
_ABBREVIATION = re.compile(
    r"(?:^|[\s(])(?:e\.g|i\.e|etc|vs|cf|no|nos|fig|sec|eq|approx|dr|mr|mrs|ms|prof|[A-Z])$", re.I
)


class Outline:
    """The structure of one document, and the ways to cut it."""

    def __init__(self, text: str, name: str, *, document_id: str = "document", file_type: str = ""):
        self.text, self.name, self._id = text, name, document_id
        self._lines = self._read_lines()
        if file_type in _WHOLE_FILE:
            self.headings: list[_Heading] = []
            self._blocks = [_Block(0, len(text), "code")]
        else:
            fixed = self._fixed_blocks()
            self.headings = self._find_headings(fixed)
            self._blocks = self._find_blocks(fixed)
        self._heading_starts = [h.start for h in self.headings]
        self._block_starts = [b.start for b in self._blocks]

    # Reading

    def _read_lines(self) -> list[_Line]:
        lines, at = [], 0
        for raw in self.text.split("\n"):
            lines.append(_Line(at, at + len(raw), raw))
            at += len(raw) + 1
        return lines

    def _fixed_blocks(self) -> dict[int, tuple[int, str]]:
        """Code between fences and HTML elements, as first line -> (line after the last, kind)."""
        blocks: dict[int, tuple[int, str]] = {}
        endings: dict[str, list[int]] = {}
        for n, line in enumerate(self._lines):
            if m := _FENCE.match(line.text):
                if line.text.strip().strip(m.group(1)[0]) == "":
                    endings.setdefault(m.group(1)[0], []).append(n)
            for tag in re.findall(r"</(table|pre|figure|svg)>", line.text, re.I):
                endings.setdefault(tag.lower(), []).append(n)
        n = 0
        while n < len(self._lines):
            line = self._lines[n].text
            fence, element = _FENCE.match(line), _ELEMENT.match(line)
            if fence or element:
                what = fence.group(1)[0] if fence else element.group(1).lower()  # type: ignore[union-attr]
                possible = endings.get(what, [])
                at = bisect_left(possible, n + 1 if fence else n)
                while fence and at < len(possible):  # a longer fence can hold shorter ones
                    if len(self._lines[possible[at]].text.strip()) >= len(fence.group(1)):
                        break
                    at += 1
                if at < len(possible):  # one that is never closed is just text
                    kind = {"table": "table", "figure": "figure", "svg": "figure"}.get(what, "code")
                    blocks[n] = (possible[at] + 1, kind)
                    n = possible[at] + 1
                    continue
            n += 1
        return blocks

    def _find_headings(self, fixed: dict[int, tuple[int, str]]) -> list[_Heading]:
        visible: list[_Line | None] = []  # None is a fixed block
        blank_before: list[bool] = []
        n, blank = 0, True
        while n < len(self._lines):
            if n in fixed:
                visible.append(None)
                blank_before.append(blank)
                n, blank = fixed[n][0], False
                continue
            line = self._lines[n]
            if line.text.strip():
                visible.append(line)
                blank_before.append(blank)
                blank = False
            else:
                blank = True
            n += 1

        markdown: list[_Heading] = []
        candidates: list[_Candidate] = []
        used: set[int] = set()
        for i, line in enumerate(visible):
            if line is None or i in used:
                continue
            below = visible[i + 1] if i + 1 < len(visible) else None
            joined = below is not None and not blank_before[i + 1]
            text = line.text.strip()
            if m := _MARKDOWN.match(line.text):
                markdown.append(_Heading(line.start, len(m.group(1)), m.group(2).strip("*_ ")))
                continue
            # A title with a line of === or --- under it.
            if (
                joined
                and blank_before[i]
                and len(text) <= 120
                and _kind(line.text) in ("text", "caption", "list")
            ):
                if m := re.fullmatch(r"(={3,}|-{3,})", below.text.strip()):  # type: ignore[union-attr]
                    markdown.append(_Heading(line.start, 1 if m.group(1)[0] == "=" else 2, text.strip("*_ ")))
                    used.add(i + 1)
                    continue
            if _kind(line.text) in ("table", "figure"):
                continue
            previous = visible[i - 1] if i else None
            before = previous.text.strip() if previous and not blank_before[i] else ""
            c = _candidate(i, line, before, below.text if below else "")
            if c is None:
                continue
            # “Chapter 3” with its title on the next line.
            bare = _NAMED.match(c.heading.title)
            if bare and not bare.group(4) and below:
                title = below.text.strip().strip("*_ ")
                other = _candidate(i + 1, below, "", "x")
                if (
                    _is_title(title, 80)
                    and _kind(title) == "text"
                    and (other is None or other.kind in ("capitals", "bold"))
                ):
                    c.heading.title += f": {title}"
                    used.add(i + 1)
            candidates.append(c)
        if len(markdown) >= _MANY:  # the author marked the headings, so a lone “1.” is a list
            candidates = [
                c
                for c in candidates
                if c.kind != "capitals" and not (c.kind == "number" and len(c.numbers) == 1)
            ]
        plain = [c.heading for c in _in_sequence(_drop_lists(candidates))]
        return sorted(markdown + plain, key=lambda h: h.start)

    def _find_blocks(self, fixed: dict[int, tuple[int, str]]) -> list[_Block]:
        blocks: list[_Block] = []
        heading_starts = {h.start for h in self.headings}
        n, blank = 0, True
        while n < len(self._lines):
            line = self._lines[n]
            current = blocks[-1] if blocks else None
            if n in fixed:
                n, kind = fixed[n]
                blocks.append(_Block(line.start, line.end, kind))
                blank = True
                continue
            n += 1
            if not line.text.strip():
                blank = True
                continue
            indented = line.text.startswith(("    ", "\t"))
            if line.start in heading_starts:
                kind = "heading"
            elif current and current.kind == "list" and (indented or line.text.startswith("  ") or not blank):
                kind = "list" if _kind(line.text) in ("text", "list") or indented else _kind(line.text)
            elif blank and indented and _kind(line.text) == "text":
                kind = "code"
            elif current and current.kind == "code" and indented:
                kind = "code"
            else:
                kind = _kind(line.text)
            joins = kind not in ("heading", "caption") and current is not None and current.kind == kind
            if joins and (not blank or kind in ("list", "code")):
                pass
            elif current and not blank and current.kind == "caption" and kind == "text":
                pass  # a caption that runs over two lines
            else:
                blocks.append(_Block(line.start, line.end, kind))
            blank = False
        for block, after in pairwise(blocks):
            block.end = after.start
        if blocks:
            blocks[0].start, blocks[-1].end = 0, len(self.text)
        return blocks

    # Where a range can be cut. Every function returns positions strictly inside it.

    def _headings_in(self, start: int, end: int) -> list[_Heading]:
        return self.headings[
            bisect_right(self._heading_starts, start) : bisect_left(self._heading_starts, end)
        ]

    def _blocks_in(self, start: int, end: int) -> list[_Block]:
        """The blocks that overlap the range."""
        return self._blocks[
            max(bisect_right(self._block_starts, start) - 1, 0) : bisect_left(self._block_starts, end)
        ]

    def _belongs_together(self, a: _Block, b: _Block) -> bool:
        if a.kind == "heading":
            return True
        structured = ("table", "list", "code", "figure")
        if (a.kind == "caption" and b.kind in structured) or (a.kind in structured and b.kind == "caption"):
            return True
        words = self.text[max(a.start, a.end - 200) : a.end].rstrip()
        if a.kind != "text" or not words:
            return False
        if b.kind in structured:  # “The limits are:”
            return words[-1] in ":\uff1a\u1361"
        # A sentence that a page break cuts in two.
        first = self.text[b.start : b.start + 80].lstrip()[:1]
        return b.kind == "text" and first.islower() and words[-1] not in ".!?:;"

    def _between_groups(self, start: int, end: int) -> list[int]:
        pairs = pairwise(self._blocks_in(start, end))
        return [b.start for a, b in pairs if not self._belongs_together(a, b)]

    def _between_blocks(self, start: int, end: int) -> list[int]:
        return [b.start for a, b in pairwise(self._blocks_in(start, end)) if a.kind != "heading"]

    def _line_starts(self, start: int, end: int) -> list[_Line]:
        lines = self._lines[
            bisect_left(self._all_line_starts, start) : bisect_left(self._all_line_starts, end)
        ]
        return [line for line in lines if line.text.strip()]

    @cached_property
    def _all_line_starts(self) -> list[int]:
        return [line.start for line in self._lines]

    def _between_units(self, start: int, end: int) -> list[int]:
        """Rows of a table, items of a list, sections of code and sentences."""
        cuts: list[int] = []
        for block in self._blocks_in(start, end):
            lo, hi = max(block.start, start), min(block.end, end)
            if block.kind in ("text", "caption", "heading"):
                cuts += self._sentences(lo, hi)
                continue
            lines = self._line_starts(lo, hi)
            if block.kind == "table":
                heads = 2 if len(lines) > 1 and re.fullmatch(r"[\s|:+=-]+", lines[1].text) else 1
                if lo > block.start:
                    heads = 0
                cuts += [line.start for line in lines[heads + 1 if heads else 1 :]]
            else:
                inside = lines[1:-1] if block.kind == "code" else lines
                indents = [len(line.text) - len(line.text.lstrip()) for line in inside]
                least = min(indents, default=0)
                if block.kind == "list":
                    marked = [i for line, i in zip(inside, indents, strict=True) if _ITEM.match(line.text)]
                    least = min(marked, default=0)
                for line, indent in zip(inside, indents, strict=True):
                    opens = (
                        _ITEM.match(line.text) if block.kind == "list" else line.text.strip()[0] not in "}])"
                    )
                    if indent <= least and opens:
                        cuts.append(line.start)
        return [c for c in cuts if start < c < end]

    def _between_lines(self, start: int, end: int) -> list[int]:
        """Every line of what has lines, and sentences for the rest."""
        cuts: list[int] = []
        for block in self._blocks_in(start, end):
            lo, hi = max(block.start, start), min(block.end, end)
            if block.kind not in ("text", "caption", "heading"):
                cuts += [line.start for line in self._line_starts(lo, hi)]
        return sorted({c for c in cuts + self._sentences(start, end) if start < c < end})

    def _sentences(self, start: int, end: int) -> list[int]:
        cuts = []
        for m in _SENTENCE.finditer(self.text, start, end):
            following = self.text[m.end() : m.end() + 2].lstrip("\"'\u201c\u2018([")[:1]
            if following.islower() or _ABBREVIATION.search(self.text, max(start, m.start() - 8), m.start()):
                continue
            cuts.append(m.end())
        return cuts

    def _between_words(self, start: int, end: int) -> list[int]:
        return [m.end() for m in re.compile(r"\s+").finditer(self.text, start, end) if m.end() < end]

    # Cutting

    def split(self, limit: int = LIMIT, start: int = 0, end: int | None = None) -> list[tuple[int, int]]:
        """Cut the document, or a range of it, so that every part with its context is shorter than `limit`."""
        end = len(self.text) if end is None else end
        most = int(limit * _MARGIN) - self._context_size(limit)
        if end - start <= most:
            return [(start, end)]
        few = min(2_000, most // 10)  # too little for a part of its own
        pieces: list[tuple[int, int]] = []
        for a, b in self._by_section(start, end, most, few, -1):
            if pieces and min(b - a, pieces[-1][1] - pieces[-1][0]) < few and b - pieces[-1][0] <= most:
                pieces[-1] = (pieces[-1][0], b)
            else:
                pieces.append((a, b))
        return pieces

    def split_near_half(self, start: int, end: int) -> list[tuple[int, int]]:
        most = (end - start) * 0.6
        return self.split(int((most + _CONTEXT) / _MARGIN) + 1, start, end)

    @staticmethod
    def _context_size(limit: int) -> int:
        return min(_CONTEXT, limit // 4)

    def _by_section(self, start: int, end: int, most: int, few: int, above: int) -> list[tuple[int, int]]:
        """Whole sections, as many as fit. One that doesn't fit is cut at its own subsections, and so on."""
        ranks = [h.rank for h in self._headings_in(start, end) if h.rank > above]
        if not ranks:
            return self._by_text(start, end, most, 0)
        rank = min(ranks)
        edges = [start, *(h.start for h in self._headings_in(start, end) if h.rank == rank), end]
        pieces: list[tuple[int, int]] = []
        current = start
        for a, b in pairwise(edges):
            if b - current <= most:
                continue
            if a > current and (b - a <= most or a - current > few):
                pieces.append((current, a))
                current = a
            if b - current > most:
                # A few words in front of the first subsection stay with it.
                pieces += self._by_section(current, b, most, few, rank)
                current = b
                if pieces[-1][1] - pieces[-1][0] < few:
                    current = pieces.pop()[0]
        if current < end:
            pieces.append((current, end))
        return pieces

    def _by_text(self, start: int, end: int, most: int, level: int) -> list[tuple[int, int]]:
        if end - start <= most:
            return [(start, end)]
        ways = (
            self._between_groups,
            self._between_blocks,
            self._between_units,
            self._between_lines,
            self._between_words,
        )
        if level == len(ways):
            return [(at, min(at + most, end)) for at in range(start, end, most)]
        edges = [start, *(c for c in ways[level](start, end) if start < c < end), end]
        pieces: list[tuple[int, int]] = []
        current = start
        for a, b in pairwise(edges):
            if b - current <= most:
                continue
            if a > current and b - a <= most:  # what has to be cut anyway can start in the space that is left
                pieces.append((current, a))
                current = a
            if b - current > most:
                inner = self._by_text(current, b, most, level + 1)
                pieces += inner[:-1]
                current = inner[-1][0]  # what follows can fill this one up
        pieces.append((current, end))
        return pieces

    # Describing

    @cached_property
    def main_title(self) -> tuple[str, int | None]:
        """The title in the document, and which heading it is, if it is one."""
        lines = [line for line in self._lines[:50] if line.text.strip()][:2]
        if self.headings and lines and self.headings[0].start == lines[0].start:
            first, others = self.headings[0], self.headings[1:]
            if not others:
                return first.title, 0
            under = self.text[first.start : others[0].start].split("\n", 1)[-1].strip()
            subtitle = "\n" not in under and len(under) <= 150 and not under.endswith(".")
            if all(h.rank > first.rank for h in others) or (subtitle and others[0].rank == first.rank):
                numbered = _NUMBERED.match(first.title) or _NAMED.match(first.title)
                return (self.name, None) if numbered else (first.title, 0)
            return self.name, None
        if lines and self._blocks[0].kind in ("text", "caption"):
            title = lines[0].text.strip().strip("*_ ")
            follows = lines[1].text.strip() if len(lines) > 1 else ""
            if _is_title(title, 120) and title[-1] != ":" and len(follows) <= 150:
                return title, None
        return self.name, None

    def _place(self, start: int, end: int) -> tuple[list[str], list[str]]:
        """Titles from the top of the document down to this range, and the headings inside it."""
        title_index = self.main_title[1]
        path: list[int] = []
        for n in range(bisect_right(self._heading_starts, start)):
            path = [p for p in path if self.headings[p].rank < self.headings[n].rank] + [n]
        inside = list(
            range(bisect_right(self._heading_starts, start), bisect_left(self._heading_starts, end))
        )
        top = min((self.headings[n].rank for n in inside), default=10**6)
        around = [n for n in path if self.headings[n].rank < top]
        members = path[len(around) :][:1] + [n for n in inside if self.headings[n].rank == top]
        around, members = ([n for n in group if n != title_index] for group in (around, members))
        titles = [self.headings[n].title for n in around]
        if members:
            first, last = self.headings[members[0]].title, self.headings[members[-1]].title
            titles.append(first if len(members) == 1 else f"{_short(first, 70)} \u2013 {_short(last, 70)}")
        own = [path[-1]] if path and self.headings[path[-1]].start == start else []
        return titles, [self.headings[n].title for n in own + inside]

    def _context(self, which: str, titles: list[str], start: int, size: int) -> str:
        lines = [f"{which} of the document \u201c{_short(self.name, 120)}\u201d."]
        if self.main_title[0] != self.name:
            lines.append(f"Title: {_short(self.main_title[0], 120)}")
        if titles:
            lines.append("Section: " + _short(" > ".join(_short(t, 145) for t in titles), 300))
        block = self._blocks_in(start, start + 1)[0]
        lead = self.text[block.start : start].strip()
        if lead and block.kind == "table":
            lines.append(f"It starts inside a table with this header: {_short(lead.split(chr(10))[0], 220)}")
        elif lead and block.kind in ("list", "code"):
            lines.append(f"It starts inside a {'list' if block.kind == 'list' else 'block of code'}.")
        elif start and self._continues(start):
            lines.append("It continues this section from the part before it.")
        return _short("\n".join(lines), size - 2)

    def context(self, start: int, end: int) -> str:
        """Where a range belongs, without its number."""
        return self._context("One part", self._place(start, end)[0], start, _CONTEXT)

    def _continues(self, start: int) -> bool:
        at = bisect_right(self._heading_starts, start) - 1
        return at >= 0 and self._heading_starts[at] != start

    def describe(self, ranges: list[tuple[int, int]], limit: int = LIMIT) -> list[Part]:
        parts = []
        for number, (start, end) in enumerate(ranges, 1):
            titles, headings = self._place(start, end)
            sequence = f"{number} of {len(ranges)}"
            part = Part(
                chunk_id=f"{self._id}-{number:03}",
                document_name=self.name,
                main_title=self.main_title[0],
                section_title=titles[0] if titles else self.main_title[0],
                subsection_title=" > ".join(titles[1:]) or None,
                character_count=0,
                number=number,
                total=len(ranges),
                sequence=sequence,
                headings=headings,
                start=start,
                end=end,
                context=self._context(f"Part {sequence}", titles, start, self._context_size(limit)),
            )
            part.character_count = len(content(part, self.text))
            parts.append(part)
        return parts


def _short(text: str, most: int) -> str:
    return text if len(text) <= most else text[: most - 1].rstrip() + "\u2026"


def split_document(
    text: str, name: str, *, document_id: str = "document", file_type: str = "", limit: int = LIMIT
) -> list[Part]:
    """The parts of a document in order. A document that isn't longer than `limit` is not split and has none."""
    if len(text) <= limit:
        return []
    outline = Outline(text, name, document_id=document_id, file_type=file_type)
    return outline.describe(outline.split(limit), limit)
