"""Reading a document that is too long for the model to read at once, part by part.

Agents keep the parts as (start, end) pairs in their state. When an answer about one part turns out too long for the
model to finish, that part is cut in two and both halves are tried.
"""

from dataclasses import dataclass
from functools import cached_property

from app.splitting import Outline

Span = tuple[int, int]


def progress(number: int, total: int, following: int | None) -> dict[str, int]:
    """For the agent log: which part this was, counted from 0, and which one is next."""
    if total == 1:
        return {}
    return {"part": number + 1, "parts": total} | ({} if following is None else {"next_part": following + 1})


_TOO_SMALL = 4_000  # characters. When even this fails, cutting is not the answer.


@dataclass
class Reader:
    title: str
    text: str
    spans: list[Span]
    file_type: str = ""

    @classmethod
    def whole(cls, title: str, text: str, file_type: str = "") -> "Reader":
        return cls(title, text, [(0, len(text))], file_type)

    @cached_property
    def _outline(self) -> Outline:
        return Outline(self.text, self.title, file_type=self.file_type)

    def text_of(self, span: Span) -> str:
        return self.text[slice(*span)]

    def context(self, span: Span, spans: list[Span] | None = None) -> str:
        """Where a part belongs, in words. Nothing if the document is read in one piece."""
        start, end = span
        if end - start == len(self.text):
            return ""
        if spans is None:
            return self._outline.context(start, end)
        parts = self._outline.describe([(s, e) for s, e in spans])
        return next(p.context for p in parts if p.start == start)

    def cut(self, spans: list[Span], number: int) -> list[Span] | None:
        """The spans with one of them cut in two, or None if it is too small for that."""
        start, end = spans[number]
        if end - start < _TOO_SMALL:
            return None
        halves = self._outline.split_near_half(start, end)
        return [*spans[:number], *halves, *spans[number + 1 :]]
