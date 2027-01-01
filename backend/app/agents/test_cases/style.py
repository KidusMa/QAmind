"""How the sample test cases are written, as far as it can be measured, and how to give a new case the same form."""

import re
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from app.agents.test_cases.schema import WrittenCase
from app.testing.samples import Sample, unnumbered

# Such as “TC_LOGIN_001 - ” at the start of a title.
_ID = re.compile(r"^([A-Z][A-Z0-9]*(?:[_-][A-Z0-9]*[A-Z][A-Z0-9]*)*[_-]?)(\d{1,5})(\s*[:.|–—-]\s*|\s+)(?=\S)")
_CHECKS = r"(?:check|verify|validate|ensure|confirm|test|checks|verifies|validates|ensures|confirms|tests)"
_LEAD = re.compile(
    rf"^((?:this (?:test )?(?:case )?)?(?:to )?{_CHECKS}(?: (?:that|whether|if))?)\s+(?=\S)", re.I
)
_CLAUSE = re.compile(r"\b(?:can|can[’']t|cannot|should|must|is|are|does|will)\b", re.I)
_START = re.compile(r"^(?:the )?(?:user )?(?:opens?|launch(?:es)?|starts?|go(?:es)? to|navigates? to|visits?|logs? ?in|signs? ?in)\b", re.I)  # fmt: skip
_GENERAL = re.compile(r"\b(?:app|application|site|website|url|browser|home ?page|log ?in|sign ?in|signed|logged)\b", re.I)  # fmt: skip
_SIGN_IN = re.compile(r"\b(?:log(?:s|ged|ging)? ?in|sign(?:s|ed|ing)? ?in|login|register|registration|password reset)\b", re.I)  # fmt: skip
_FINAL_CHECK = re.compile(rf"^(?:the )?(?:user )?(?:{_CHECKS}|observes?|see|look at)\b", re.I)


def title_key(title: str) -> str:
    """The same for a title with another number in front, so that a second run adds nothing twice."""
    return _ID.sub("", title).casefold()


def _most(found: Iterable) -> object | None:
    """What at least half of the samples have in common."""
    values = list(found)
    if not values:
        return None
    value, count = Counter(values).most_common(1)[0]
    return value if value is not None and count * 2 >= len(values) else None


def _full_stops(texts: list[str]) -> bool | None:
    return _most(t.rstrip().endswith(".") for t in texts if t.strip())


def _stopped(text: str, wanted: bool | None) -> str:
    text = text.rstrip()
    if wanted is None or not text or text.endswith(("...", "?", "!", ":", "]")):
        return text
    if text.endswith("."):
        return text if wanted else text[:-1]
    return text + "." if wanted else text


@dataclass
class Style:
    samples: list[Sample]

    def __post_init__(self):
        s = self.samples
        self.id = (
            next((m.groups() for x in s if (m := _ID.match(x.title))), None)
            if self._half(_ID.match)
            else None
        )
        self.last_id = max((int(m[2]) for x in s if (m := _ID.match(x.title))), default=0)
        bare = [_ID.sub("", x.title) for x in s]
        self.title_lead = _most(m[1] if (m := _LEAD.match(t)) else None for t in bare)
        # “Send money to a payee” rather than “A customer can send money”.
        self.title_acts = not _most(bool(_CLAUSE.search(t)) for t in bare)
        described = [x.description for x in s if x.description]
        self.describes = len(described) * 2 >= len(s)
        self.description_lead = _most(m[1] if (m := _LEAD.match(t)) else None for t in described)
        self.expects_should = bool(_most(bool(re.search(r"\bshould\b", x.expected, re.I)) for x in s))
        self.uses_data = any(x.test_data for x in s)
        self.user_does = bool(
            _most(bool(x.steps) and x.steps[0].lower().startswith(("user ", "the user ")) for x in s)
        )
        self.user = next(
            (m[0] for x in s for t in x.steps if (m := re.match(r"(?:the )?user ", t, re.I))), "User "
        )
        self.final_check = _most(bool(x.steps) and bool(_FINAL_CHECK.match(x.steps[-1])) for x in s)
        self.stops = {
            "title": _full_stops([x.title for x in s]),
            "description": _full_stops(described),
            "preconditions": _full_stops([p for x in s for p in x.preconditions]),
            "steps": _full_stops([p for x in s for p in x.steps]),
            "expected": _full_stops([p for x in s for p in x.expected.split("\n")]),
        }
        many = [x.expected.split("\n") for x in s if "\n" in x.expected.strip()]
        self.expected_lines = len(many) * 2 >= len(s) and bool(many)
        self.expected_mark = ""
        if self.expected_lines and (m := re.match(r"\s*(1[.)]|[-*•])\s", many[0][0])):
            self.expected_mark = m[1]
        # What is true of every test in the application, not only of what the sample is about.
        others = [x for x in s if not _SIGN_IN.search(x.title)]
        self.opening = next((o for x in others if (o := self._opening(x))), [])
        self.standing = next(
            (p for x in others if (p := [t for t in x.preconditions if _GENERAL.search(t)])), []
        )

    @classmethod
    def plain(cls) -> "Style":
        """For when there are no samples: full sentences as titles, and all test data."""
        style = cls([])
        style.title_acts, style.uses_data = False, True
        return style

    def _half(self, has: Callable[[str], object]) -> bool:
        return sum(bool(has(x.title)) for x in self.samples) * 2 >= len(self.samples)

    @staticmethod
    def _opening(sample: Sample) -> list[str]:
        opening = []
        for step in sample.steps[:-1]:
            if not (_START.match(step) and _GENERAL.search(step)):
                break
            opening.append(step)
        return opening

    def expected(self, results: list[str]) -> str:
        results = [_stopped(r, self.stops["expected"]) for r in results]
        if not self.expected_lines:
            return " ".join(_stopped(r, True) if n < len(results) else r for n, r in enumerate(results, 1))
        mark = self.expected_mark
        return "\n".join(
            f"{n}{mark[1:]} {r}" if mark[:1] == "1" else f"{mark} {r}" if mark else r
            for n, r in enumerate(results, 1)
        )

    def tidy(self, case: WrittenCase) -> WrittenCase:
        """The case without differences in form that nobody should have to correct by hand."""
        expected = case.expected.strip()
        return case.model_copy(
            update={
                "title": _stopped(case.title, self.stops["title"]),
                "description": _stopped(case.description, self.stops["description"]),
                "preconditions": [
                    _stopped(unnumbered(p), self.stops["preconditions"]) for p in case.preconditions
                ],
                "steps": [_stopped(unnumbered(p), self.stops["steps"]) for p in case.steps],
                "expected": "\n".join(_stopped(p, self.stops["expected"]) for p in expected.split("\n")),
            }
        )

    def number(self, cases: list[WrittenCase], taken: list[str], subject: str) -> list[WrittenCase]:
        """Titles with ids that continue those of the samples, if the samples have them."""
        if self.id is None:
            return cases
        prefix, digits, separator = self.id
        parts = re.findall(r"[A-Z0-9]+|[_-]", prefix)
        words = [n for n, p in enumerate(parts) if p not in "_-"]
        if len(words) > 1 and parts[words[-1]].lower() not in subject.lower():
            # TC_LOGIN_001 names a feature, and this is about another one.
            mark = next(p for p in parts if p in "_-")
            parts[words[-1]] = mark.join(re.findall(r"[A-Z0-9]+", subject.upper())[:3]) or parts[words[-1]]
            prefix = "".join(parts)
            last = 0
        else:
            last = self.last_id
        for title in taken:
            if (m := _ID.match(title)) and m[1] == prefix:
                last = max(last, int(m[2]))
        numbered = []
        for n, case in enumerate(cases, last + 1):
            title = f"{prefix}{n:0{len(digits)}d}{separator}{_ID.sub('', case.title)}"
            numbered.append(case.model_copy(update={"title": title}))
        return numbered

    def differences(self, cases: list[WrittenCase]) -> list[str]:
        """What a person should look at, because the new cases differ from the samples in more than their form."""
        notes = []
        if not cases:
            return notes
        fewest, most = min(len(x.steps) for x in self.samples), max(len(x.steps) for x in self.samples)
        short = sum(len(c.steps) < fewest - 1 for c in cases)
        long = sum(len(c.steps) > most * 2 for c in cases)
        if short:
            notes.append(
                f"{short} of {len(cases)} have clearly fewer steps than your samples, usually because the document doesn’t describe the screens."
            )
        if long:
            notes.append(f"{long} of {len(cases)} have more than twice as many steps as your samples.")
        if all(x.preconditions for x in self.samples) and (bare := sum(not c.preconditions for c in cases)):
            notes.append(f"{bare} of {len(cases)} have no preconditions, although your samples do.")
        return notes
