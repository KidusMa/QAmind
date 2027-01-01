"""A fixed-rule analysis for English documents. It needs no model and never leaves the server.

It catches wording problems and common omissions. It does not understand the product.
"""

import re
from dataclasses import dataclass

from app.agents.requirements.schema import (
    Actor,
    Ambiguity,
    BusinessRule,
    ChecklistItem,
    CriteriaGap,
    Extraction,
    Gap,
    Improvement,
    Requirement,
    Review,
    Risk,
)

_MODAL = re.compile(
    r"\b(shall|must|should|will be able to|needs? to|has to|have to|can ?not|may not)\b", re.I
)
_STORY = re.compile(r"\bas an? ([\w /-]{2,40}?),? I (?:want|need|would like|can|should)\b", re.I)
_SUBJECT = re.compile(
    r"\b(?:the|an?|each|every|all) ((?:[a-z]+ )?(?:users?|customers?|admins?|administrators?|managers?|agents?|"
    r"operators?|merchants?|approvers?|auditors?|tellers?|patients?|doctors?|guests?|members?))\b"
    r"(?= (?:shall|must|should|can|will|may|needs?)\b)",
    re.I,
)
_CONSTRAINT = re.compile(
    r"\b(if|unless|only|cannot|can not|must not|may not|shall not|at least|at most|maximum|minimum|no more than|"
    r"up to|within|before|after|exceeds?|greater than|less than)\b",
    re.I,
)
_CRITERIA_HEADING = re.compile(r"^\W*acceptance criteria\W*$", re.I)
_GIVEN = re.compile(r"^\W*(given|when|then|and)\b", re.I)
_BULLET = re.compile(r"^\s*(?:[-*\u2022\u25cf]|\d+[.)])\s+")

_VAGUE: dict[str, str] = {
    r"fast|quick(?:ly)?|responsive|timely|promptly|as soon as possible|real[- ]time": "What is the longest acceptable time, and under what load?",
    r"user[- ]friendly|intuitive|easy to use|easily|simple|seamless(?:ly)?": "What would a tester observe that shows this is met?",
    r"secure(?:ly)?": "Which protections are required, and against which threats?",
    r"appropriate(?:ly)?|suitable|proper(?:ly)?|adequate|reasonable|sufficient|relevant": "Which cases count, and who decides?",
    r"etc\.?|and so on|and/or|such as|including but not limited to": "What is the complete list?",
    r"some|several|many|few|various|multiple": "How many exactly, or what is the limit?",
    r"scalable|robust|reliable|efficient(?:ly)?|flexible|modern": "What measurable target applies?",
    r"if possible|where possible|if necessary|as needed|when needed|optionally": "When exactly does this apply?",
    r"usually|normally|generally|often|sometimes|periodically|regularly|frequently": "What happens in the other cases, and how often is it?",
}
_VAGUE_RE = [(re.compile(rf"\b(?:{words})(?!\w)", re.I), question) for words, question in _VAGUE.items()]

_TOPICS: list[tuple[str, str, str, str]] = [
    (
        r"error|fail(?:s|ed|ure)?|invalid|unavailable|retry",
        "Failure behavior",
        "Nothing says what happens when an operation fails or input is invalid.",
        "high",
    ),
    (
        r"permission|role|authori[sz]|access control|only (?:the )?(?:admin|owner|manager)",
        "Who may do what",
        "No roles or permissions are described.",
        "high",
    ),
    (
        r"\d+\s*(?:ms|milliseconds?|seconds?|secs?|minutes?)\b|response time|latency|concurrent",
        "Performance target",
        "No response time or load target is given, so performance can't be tested.",
        "medium",
    ),
    (
        r"accessib|wcag|screen reader|keyboard",
        "Accessibility",
        "No accessibility standard is named.",
        "medium",
    ),
    (
        r"audit|\blogs?\b|logged|logging|history",
        "Audit and logging",
        "Nothing says which actions are recorded.",
        "medium",
    ),
    (
        r"retention|retain|delet|archiv|purge",
        "Data lifecycle",
        "Nothing says how long data is kept or how it is removed.",
        "medium",
    ),
    (
        r"locali[sz]|language|currenc|time ?zone|translat",
        "Languages and regions",
        "Languages, currencies and time zones are not mentioned.",
        "low",
    ),
    (
        r"browser|mobile|ios|android|device|desktop",
        "Supported platforms",
        "No browsers or devices are listed.",
        "low",
    ),
]


@dataclass
class _Line:
    text: str
    criterion: bool


def _lines(text: str) -> list[_Line]:
    """Sentences and bullets, each marked with whether it is an acceptance criterion."""
    result: list[_Line] = []
    in_criteria = False
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        if _CRITERIA_HEADING.match(line):
            in_criteria = True
            continue
        given = bool(_GIVEN.match(line)) and not re.match(r"^\W*and\b", line, re.I)
        if in_criteria and not (_BULLET.match(raw) or given or _GIVEN.match(line)):
            in_criteria = False
        if in_criteria or given:
            result.append(_Line(_BULLET.sub("", line), True))
            continue
        if line.startswith("#"):
            continue
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'])", _BULLET.sub("", line)):
            result.append(_Line(sentence.strip(), False))
    return result


def _title(sentence: str) -> str:
    story = _STORY.search(sentence)
    body = sentence[story.end() :] if story else sentence
    words = re.sub(r"^\W*(?:to )?", "", body).rstrip(".").split()
    title = " ".join(words[:8]) + (" \u2026" if len(words) > 8 else "")
    return title[:1].upper() + title[1:]


def extract(title: str, text: str) -> Extraction:
    actors: dict[str, Actor] = {}
    rules: list[BusinessRule] = []
    requirements: list[Requirement] = []
    for line in _lines(text):
        if line.criterion:
            if requirements:
                requirements[-1].acceptance_criteria.append(line.text)
            continue
        for match in (*_STORY.finditer(line.text), *_SUBJECT.finditer(line.text)):
            name = match.group(1).strip().lower()
            singular = name[:-1] if name.endswith("s") else name
            actors.setdefault(singular, Actor(name=singular.capitalize(), role="", quote=line.text))
        story = bool(_STORY.search(line.text))
        modal = bool(_MODAL.search(line.text))
        if story or modal:
            requirements.append(
                Requirement(
                    title=_title(line.text), statement=line.text, acceptance_criteria=[], quote=line.text
                )
            )
        if modal and not story and (_CONSTRAINT.search(line.text) or re.search(r"\d", line.text)):
            rules.append(BusinessRule(statement=line.text, quote=line.text))
    summary = (
        f"\u201c{title}\u201d contains {_count(len(requirements), 'requirement')}, {_count(len(rules), 'business rule')} and "
        f"{_count(len(actors), 'actor')} that fixed rules could recognize."
    )
    return Extraction(
        summary=summary, actors=list(actors.values()), business_rules=rules, requirements=requirements
    )


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def review(text: str, extraction: Extraction) -> Review:
    ambiguities: list[Ambiguity] = []
    criteria: list[CriteriaGap] = []
    risks: list[Risk] = []
    improvements: list[Improvement] = []
    for n, requirement in enumerate(extraction.requirements, 1):
        ref = f"REQ-{n}"
        for pattern, question in _VAGUE_RE:
            if found := pattern.search(requirement.statement):
                word = found.group(0)
                ambiguities.append(
                    Ambiguity(
                        title=f"\u201c{word}\u201d is not defined",
                        problem=f"\u201c{word}\u201d can't be tested as written, and engineers can read it differently.",
                        question=question,
                        severity="medium",
                        requirement_ids=[ref],
                        quote=requirement.quote,
                    )
                )
        if re.search(r"\bshould\b", requirement.statement, re.I):
            improvements.append(
                Improvement(
                    title="Say whether this is mandatory",
                    reason="\u201cShould\u201d leaves open whether this can be skipped.",
                    suggested_text=re.sub(r"\bshould\b", "must", requirement.statement, flags=re.I),
                    quote=requirement.quote,
                )
            )
        if not requirement.acceptance_criteria:
            criteria.append(
                CriteriaGap(
                    requirement_id=ref,
                    detail="This requirement has no acceptance criteria.",
                    suggested_criteria=[],
                )
            )
    for match in re.finditer(
        r"[^\n]*\b(?:TBD|TBC|TODO|to be (?:decided|defined|confirmed|determined))\b[^\n]*", text, re.I
    ):
        risks.append(
            Risk(
                title="Open decision in the text",
                detail="Work that depends on this can't start or be tested.",
                severity="high",
                requirement_ids=[],
                quote=match.group(0).strip(),
            )
        )
    sensitive = re.search(
        r"[^\n.]*\b(password|card number|payment|personal data|medical|health record|account number)\b[^\n.]*",
        text,
        re.I,
    )
    if sensitive and not re.search(r"encrypt|hash(?:ed)?|\bTLS\b|mask(?:ed)?|PCI|GDPR|HIPAA", text, re.I):
        risks.append(
            Risk(
                title="Sensitive data without protection",
                detail=f"The document mentions \u201c{sensitive.group(1)}\u201d but no encryption, masking or compliance rule.",
                severity="high",
                requirement_ids=[],
                quote=sensitive.group(0).strip(),
            )
        )
    missing = [
        Gap(title=name, detail=detail, severity=severity, requirement_ids=[])  # type: ignore[arg-type]
        for pattern, name, detail, severity in _TOPICS
        if not re.search(rf"\b(?:{pattern})", text, re.I)
    ]
    checklist = [
        ChecklistItem(task=f"Implement and verify: {r.title}", requirement_ids=[f"REQ-{n}"])
        for n, r in enumerate(extraction.requirements, 1)
    ]
    return Review(
        ambiguities=ambiguities,
        missing_requirements=missing,
        missing_criteria=criteria,
        risks=risks,
        improvements=improvements,
        checklist=checklist,
    )
