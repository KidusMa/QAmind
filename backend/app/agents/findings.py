"""What the performance and security agents report, in one shape, so that people can judge it, turn it into a bug, and
the sign-off can weigh it."""

import hashlib
from typing import Literal

from pydantic import BaseModel, computed_field

Severity = Literal["critical", "high", "medium", "low", "info"]
ORDER: list[Severity] = ["critical", "high", "medium", "low", "info"]


class Finding(BaseModel):
    title: str
    detail: str
    severity: Severity
    category: str  # of performance: speed, capacity, … Of security: the OWASP category, such as A01
    place: str = ""  # an address, or a file with its line
    evidence: str = ""  # never holds a secret
    recommendation: str = ""
    weakness: str = ""  # such as CWE-89
    # measured: seen in the running application. pattern: looks like a problem in the code. advisory: a known
    # vulnerability of a package. model: an AI model's judgement.
    source: Literal["measured", "pattern", "advisory", "model"] = "measured"
    part: str = ""  # which part of a security scan it comes from
    count: int = 1

    @computed_field
    @property
    def subject(self) -> str:
        """The same when a later scan finds it again, so that what people said about it still counts."""
        return f"{self.title} ({self.place})" if self.place else self.title

    @computed_field
    @property
    def key(self) -> str:
        return hashlib.sha256(self.subject.casefold().encode()).hexdigest()[:16]


def in_order(findings: list[Finding]) -> list[Finding]:
    """The worst first, without repeats."""
    kept: dict[str, Finding] = {}
    for f in findings:
        known = kept.get(f.key)
        if known is None or ORDER.index(f.severity) < ORDER.index(known.severity):
            kept[f.key] = f
    return sorted(kept.values(), key=lambda f: (ORDER.index(f.severity), f.category, f.place))


def at_least(severity: str, bar: str) -> bool:
    return ORDER.index(severity) <= ORDER.index(bar)  # type: ignore[arg-type]
