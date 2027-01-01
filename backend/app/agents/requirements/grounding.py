"""Find a quote in the source text, ignoring differences in spacing, case and typographic characters."""

import unicodedata

_SAME = str.maketrans(
    {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-", "\u00a0": " "}
)


class SourceText:
    def __init__(self, text: str):
        self._flat, self._offsets = self._flatten(text)

    @staticmethod
    def _flatten(text: str) -> tuple[str, list[int]]:
        """Normalized text, and for each of its characters the position it came from."""
        flat: list[str] = []
        offsets: list[int] = []
        for position, char in enumerate(text):
            for piece in unicodedata.normalize("NFKC", char).translate(_SAME).casefold():
                if piece.isspace():
                    if not flat or flat[-1] == " ":
                        continue
                    piece = " "
                flat.append(piece)
                offsets.append(position)
        return "".join(flat), offsets

    def find(self, quote: str) -> tuple[int, int] | None:
        needle = self._flatten(quote)[0].strip().strip("\"'").strip()
        if not needle:
            return None
        at = self._flat.find(needle)
        if at == -1:
            needle = needle.rstrip(".;,:")
            at = self._flat.find(needle) if len(needle) > 3 else -1
        if at == -1:
            return None
        return self._offsets[at], self._offsets[at + len(needle) - 1] + 1
