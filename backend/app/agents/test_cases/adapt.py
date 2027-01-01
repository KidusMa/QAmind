"""Test cases in the style of the samples, by fixed rules. For when no model is configured.

A requirement is taken apart into who does what under which condition, and put together the way the samples are. What
the requirement doesn't say, such as the way to a screen, becomes a note in [brackets] instead of an invention.
"""

import re
from dataclasses import dataclass, field
from decimal import Decimal

from app.agents.requirements.schema import Report, Section
from app.agents.test_cases.schema import WrittenCase
from app.agents.test_cases.style import Style
from app.testing.cases import Category, Datum

OPEN = "to be confirmed"
OPEN_STEP = f"[Step {OPEN}: the document doesn’t say how to do this]"

_STORY = re.compile(
    r"\bas an? (?P<who>[\w /-]{2,40}?),? I (?:want to|need to|would like to|can|should be able to)\s+(?P<what>.+?)"
    r"(?:,?\s+so that (?P<why>.+))?$",
    re.I,
)
_MODAL = re.compile(
    r"^(?:(?P<before>(?:if|when|while|after|before|once|unless)\b[^,]+),\s*)?(?P<who>[^,]+?)\s+"
    r"(?P<modal>must|shall|should|will|can|may|needs? to|ha(?:s|ve) to)(?P<no>\s+not|not)?\s+(?P<what>.+)$",
    re.I,
)
GWT = re.compile(r"^\W*given (?P<given>.+?),?\s+when (?P<when>.+?),?\s+then (?P<then>.+)$", re.I)
_EXCEPT = re.compile(r",?\s+(?:unless|except (?:if|when))\s+(?P<x>.+)$", re.I)
_CONDITION = re.compile(r",?\s+(?:if|when|once|after)\s+(?P<x>.+)$", re.I)
_PERSON = re.compile(
    r"\b(?:users?|customers?|clients?|admins?|administrators?|managers?|agents?|operators?|merchants?|approvers?|"
    r"auditors?|tellers?|patients?|doctors?|guests?|members?|employees?|students?|teachers?|visitors?|buyers?|sellers?)$",
    re.I,
)
_AMOUNT = r"(?P<n>\d(?:[\d.,]*\d)?)(?P<unit>\s?(?:%|[A-Z]{3}\b|characters?|digits?|items?|files?|MB|GB|years?|days?|attempts?|times?))?"
_AT_MOST = re.compile(rf"\b(?:more than|at most|up to|(?:a )?maximum(?: of)?|no more than|above|over|exceeds?|exceed|longer than)\s+{_AMOUNT}", re.I)  # fmt: skip
_AT_LEAST = re.compile(rf"\b(?:less than|at least|(?:a )?minimum(?: of)?|no less than|fewer than|below|under|shorter than)\s+{_AMOUNT}", re.I)  # fmt: skip
_IRREGULAR = {"be": "is", "have": "has", "do": "does", "go": "goes"}


@dataclass
class Fact:
    """One thing to test, in plain parts."""

    clause: str  # “a customer can send …”
    source: str
    category: Category
    priority: str
    refs: list[str]
    who: str = ""
    action: str = ""  # what the person does, for titles such as “Send money”
    given: list[str] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)
    data: list[Datum] = field(default_factory=list)
    results: list[str] = field(default_factory=list)


def write(report: Report, style: Style) -> list[WrittenCase]:
    written: list[Fact] = []
    seen: dict[str, Fact] = {}
    for item in report.items:
        if item.section not in {Section.requirements, Section.rules}:
            continue
        statement = " ".join((item.detail or item.title).split())
        if known := seen.get(statement.casefold()):  # a business rule is often a requirement as well
            for f in written:
                if f.source == known.source and item.id not in f.refs:
                    f.refs.append(item.id)
            continue
        found = facts(statement, item.points, item.id, style)
        seen[statement.casefold()] = found[0]
        written += found
    return [case(f, style) for f in written]


def facts(statement: str, points: list[str], ref: str, style: Style) -> list[Fact]:
    text = statement.rstrip(". ")
    if m := _STORY.search(text):
        return _story(m, statement, points, ref, style)
    if m := _MODAL.match(text):
        return _rule(m, statement, points, ref, style)
    results = [capital(p) for p in points] or [capital(text)]
    return [Fact(lower(text), statement, Category.functional, "medium", [ref], results=results)]


def _story(m: re.Match, statement: str, points: list[str], ref: str, style: Style) -> list[Fact]:
    who, what = m["who"].strip().lower(), third(m["what"])
    clause = f"{a(who)} can {what}"
    plain = [result(p, style) for p in points if not GWT.match(p)]
    scenarios = [g for p in points if (g := GWT.match(p.rstrip(". ")))]
    facts = []
    for n, g in enumerate(scenarios):
        given = [state(third(x.strip()), who) for x in re.split(r",\s*|\s+and\s+", g["given"]) if x.strip()]
        action = imperative(g["when"])
        facts.append(
            Fact(
                clause if n == 0 else f"{lower(third(g['then']))} when {third(g['when'])}",
                statement, Category.functional, "high", [ref], who, what if n == 0 else "",
                given=given,
                steps=[capital(the(what)), action] if n == 0 and action.lower() not in what.lower() else [action],
                results=[result(g["then"], style)] + (plain if n == 0 else []),
            )
        )  # fmt: skip
    if not facts:
        done = f"{capital(a(who))} {'should be able to' if style.expects_should else 'can'} {what}"
        facts = [
            Fact(clause, statement, Category.functional, "medium", [ref], who, action=what, steps=[capital(the(what))], results=plain or [done])
        ]  # fmt: skip
    return facts


def _rule(m: re.Match, statement: str, points: list[str], ref: str, style: Style) -> list[Fact]:
    who = m["who"].strip()
    what = re.sub(r"^be (?:able|allowed) to\s+", "", m["what"].strip(), flags=re.I)
    given, exception = [], None
    if m["before"]:
        condition = re.sub(r"^\w+\s+", "", m["before"])
        if m["before"].lower().startswith("unless"):
            exception = condition
        else:
            given.append(capital(condition))
    if x := _EXCEPT.search(what):
        exception, what = x["x"], what[: x.start()]
    elif x := _CONDITION.search(what):
        given.append(capital(x["x"]))
        what = what[: x.start()]
    refused = bool(m["no"])
    person = bool(_PERSON.search(who))
    actor = re.sub(r"^(?:an?|the|each|every|all)\s+", "", who, flags=re.I).lower() if person else ""
    subject = lower(who)
    only = None
    if person and not refused and (only := re.match(r"only\s+(.+)$", who, re.I)):
        who = subject = lower(only[1])
        actor = re.sub(r"^only\s+(?:an?|the)?\s*", "", actor)

    def fact(clause, category, priority, **parts) -> Fact:
        return Fact(clause, statement, category, priority, [ref], _singular(actor), **parts)

    limit = _AT_MOST.search(what) or _AT_LEAST.search(what)
    if limit and not re.search(r"\bwithin\b", what[: limit.start()], re.I):
        return _limits(limit, what, subject, person, given, refused, fact)

    if refused:
        steps = [capital(the(what))] if person else [OPEN_STEP]
        nothing = (
            "It should be refused, and nothing should change"
            if style.expects_should
            else "It is refused, and nothing changes"
        )
        return [fact(f"{subject} can’t {what}" if person else f"{subject} {_does_not(subject, what)}", Category.negative, "high", given=given, steps=steps, results=[nothing])]  # fmt: skip

    if person:
        steps = [capital(the(what))]
        results = [result(p, style) for p in points] or [_says(subject, what, style, "can ")]
        facts = [
            fact(
                f"{subject} can {what}",
                Category.functional,
                "medium",
                action=what,
                given=given,
                steps=steps,
                results=results,
            )
        ]
        if only:
            nobody = f"anyone other than {subject}"
            refusal = (
                "It should be refused, and nothing should change"
                if style.expects_should
                else "It is refused, and nothing changes"
            )
            facts.append(fact(f"{nobody} can’t {what}", Category.security, "high", given=[*given, f"Signed in as {nobody}"], steps=list(steps), results=[refusal]))  # fmt: skip
        elif m["modal"].lower() in {"must", "shall"} or m["modal"].lower().startswith(("need", "ha")):
            skipped = (
                "It should not be possible to continue"
                if style.expects_should
                else "It is not possible to continue"
            )
            facts.append(fact(f"{subject} can’t continue if they don’t {what}", Category.negative, "high", given=given, steps=[f"Try to continue without this: {the(what)}"], results=[skipped]))  # fmt: skip
        return facts

    each = re.search(r"\bfor (?:each|every) (.+)$", what, re.I)
    steps = [f"Complete one {each[1]}"] if each else [OPEN_STEP]
    results = [result(p, style) for p in points] or [_says(subject, what, style)]
    facts = [fact(f"{subject} {verb_phrase(what, _plural(subject))}", Category.functional, "medium", given=list(given), steps=steps, results=results)]  # fmt: skip
    if exception:
        holds = capital(exception)
        facts[0].given.append(capital(negated(exception)))
        no = f"should not {what}" if style.expects_should else _does_not(subject, what)
        facts.append(fact(f"{subject} {_does_not(subject, what)} if {exception}", Category.negative, "high", given=[*given, holds], steps=list(steps), results=[f"{capital(subject)} {no}"]))  # fmt: skip
    return facts


def _limits(limit, what, subject, person, given, refused, fact) -> list[Fact]:
    """The last value that is allowed, and the first that isn't."""
    word = limit[0].lower()
    reject = re.match(r"(?:reject|refuse|block|prevent|decline|deny)\s+", what, re.I)
    refused = refused or bool(reject)
    upper = limit.re is _AT_MOST
    strict = bool(re.match(r"(?:more|longer|above|over|exceed|less|fewer|below|under|shorter)", word))
    if strict and not refused:
        upper = not upper  # “must be more than 5” is a lower limit
    digits, unit = limit["n"], (limit["unit"] or "").strip()
    number, places = parse(digits)
    money = bool(re.fullmatch(r"[A-Z]{3}", unit))
    if money and unit not in {"JPY", "KRW"}:
        places = max(places, 2)  # money has cents, even where the limit is written without them
    smallest = Decimal(1).scaleb(-places) * (1 if upper else -1)
    # “Must be less than 5” leaves out 5 itself. “Must not be more than 5” allows it.
    good, bad = (number - smallest, number) if strict and not refused else (number, number + smallest)
    facts = []
    for value, allowed in ((good, True), (bad, False)):
        shown = show(value, digits, 0 if value == number else places)
        shown += unit if unit == "%" else f" {unit}" if unit else ""
        before, after = what[: limit.start()], what[limit.end() :]
        after = re.sub(r"\bper (day|week|month|year)\b", r"in one \1", after)
        verdict = "accepted" if allowed else "refused"
        verb = "are" if unit.endswith("s") and value != 1 else "is"
        steps = [f"Use the value {shown}"]
        if person and not reject:
            done = f"{before}{shown}{after}"
            clause = f"{subject} {'can' if allowed else 'can’t'} {done}"
            steps = [capital(the(done))]
        elif m := re.match(
            r"(?:reject|refuse|block|prevent|decline|deny|accept|allow|permit|support)\s+(.*)$",
            before,
            re.I | re.S,
        ):
            things = f"{m[1]}of {shown}" if m[1].strip() else shown
            clause = f"{subject} {'accepts' if allowed else 'refuses'} {things}{after}"
            steps = [f"Try {things}{after}"]
        elif re.match(r"(?:be|have|contain)\s+$", before, re.I):
            clause = f"{subject} of {shown}{after} is {verdict}"
            steps = [f"Use {subject} of {shown}{after}"]
        else:
            clause = f"{shown} is {verdict} where the limit is “{word}”"
        results = [f"{shown} {verb} accepted" if allowed else f"{shown} {verb} refused, and nothing changes"]
        data = [Datum(name="Amount" if money else "Value", value=shown)]
        facts.append(
            fact(
                clause, Category.boundary, "high", given=list(given), steps=steps, data=data, results=results
            )
        )
    return facts


def case(f: Fact, style: Style) -> WrittenCase:
    lead = style.title_lead
    title = (
        f"{lead} {f.clause}"
        if lead
        else capital(the(f.action) if f.action and style.title_acts else f.clause)
    )
    description = ""
    if style.describes:
        description = f"{style.description_lead} {f.clause}" if style.description_lead else f.source
    standing = [_for_person(p, f.who) for p in style.standing]
    results = f.results
    if style.expects_should:
        results = [
            re.sub(r"\b(?:is|are) (refused), and nothing changes\b|\b(?:is|are) accepted\b", _should, r)
            for r in results
        ]
    steps = style.opening + f.steps
    if style.final_check:
        steps = [*steps, "Check the result"]
    if style.user_does:
        steps = [
            s if s in style.opening or s.startswith("[") else style.user + verb_phrase(lower(s))
            for s in steps
        ]
    case = WrittenCase(
        title=title,
        description=description,
        category=f.category,
        priority=f.priority,
        preconditions=standing + [g for g in f.given if g not in standing],
        steps=steps,
        test_data=f.data if style.uses_data else [],
        expected=style.expected(results),
        requirement_ids=f.refs,
        browser=False,
    )
    return style.tidy(case)


def _should(m: re.Match) -> str:
    return "should be refused, and nothing should change" if m[1] else "should be accepted"


def open_steps(cases: list[WrittenCase]) -> int:
    return sum(any(OPEN in s for s in c.steps) for c in cases)


def has_limit(text: str) -> bool:
    return bool(_AT_MOST.search(text) or _AT_LEAST.search(text))


def _says(subject: str, what: str, style: Style, can: str = "") -> str:
    if style.expects_should:
        return f"{capital(subject)} should {'be able to ' if can else ''}{what}"
    return (
        f"{capital(subject)} {can}{what}"
        if can
        else f"{capital(subject)} {verb_phrase(what, _plural(subject))}"
    )


def result(text: str, style: Style) -> str:
    """A result as the samples say it: “should show” or “shows”."""
    text = capital(third(re.sub(r"^\W*then\s+", "", text.strip().rstrip("."), flags=re.I)))
    m = re.match(r"(?P<who>[^,]+?)\s+(?:must|shall|should|will)\s+(?P<what>.+)$", text, re.I)
    if m and not re.match(r"not\b", m["what"], re.I):
        return _says(m["who"], m["what"], style)
    if style.expects_should and not re.search(r"\bshould\b", text):
        return re.sub(
            r"^(.+?) (is|are|has|have|shows|show|receives|receive|sees|see|gets|get|contains|displays|appears)\b",
            lambda m: f"{m[1]} should {_BASE.get(m[2], m[2].removesuffix('s') if m[2] != 'sees' else 'see')}", text, count=1,
        )  # fmt: skip
    return text


_BASE = {"is": "be", "are": "be", "has": "have"}


def _for_person(precondition: str, who: str) -> str:
    """“User is logged in” for a test about a support agent."""
    if not who or who == "user":
        return precondition
    return re.sub(
        r"\b(user|customer)\b",
        lambda m: capital(who) if m[0][0].isupper() else who,
        precondition,
        count=1,
        flags=re.I,
    )


def state(text: str, who: str) -> str:
    """“a saved payee” as “The customer has a saved payee”."""
    if re.search(r"\b(?:is|are|has|have|was|were|exists?|contains?|\w+ed (?:in|out|as))\b", text):
        return capital(text)
    return f"The {who} has {lower(text)}"


def imperative(text: str) -> str:
    return capital(the(re.sub(r"^(?:I|we|they|the \w+|an? \w+)\s+", "", text.strip(), flags=re.I)))


def third(text: str) -> str:
    """Without the first person of a user story."""
    text = re.sub(r"\bI don['’]t\b", "they don’t", text)
    text = re.sub(r"\bI am\b", "they are", text)
    for word, other in (
        ("I", "they"),
        ("my", "their"),
        ("me", "them"),
        ("mine", "theirs"),
        ("myself", "themselves"),
    ):
        text = re.sub(rf"\b{word}\b", other, text)
    return text


def the(text: str) -> str:
    return re.sub(r"\btheir\b", "the", text)


def _plural(subject: str) -> bool:
    head = re.split(r"\s+(?:to|of|for|from|in|on|with|by|at|that|who|which)\s", subject)[0]
    return bool(re.search(r"[^su]s$", head)) and not re.match(r"(?:an?|each|every)\s", subject, re.I)


def _does_not(subject: str, what: str) -> str:
    if what.lower().startswith("be "):
        return f"{'are' if _plural(subject) else 'is'} not {what[3:]}"
    return f"{'do' if _plural(subject) else 'does'} not {what}"


def negated(condition: str) -> str:
    for word, no in (("is", "is not"), ("are", "are not"), ("has", "does not have"), ("have", "do not have")):
        if re.search(rf"\b{word}\b", condition):
            return re.sub(rf"\b{word}\b", no, condition, count=1)
    return f"This is not the case: {condition}"


def verb_phrase(what: str, plural: bool = False) -> str:
    """“charge a fee” as “charges a fee”."""
    verb, _, rest = what.partition(" ")
    if plural:
        return f"are {rest}" if verb.lower() == "be" else what
    if verb.lower() in _IRREGULAR:
        verb = _IRREGULAR[verb.lower()]
    elif re.search(r"(?:s|x|z|ch|sh|o)$", verb):
        verb += "es"
    elif re.search(r"[^aeiou]y$", verb):
        verb = verb[:-1] + "ies"
    else:
        verb += "s"
    return f"{verb} {rest}".strip()


def _singular(word: str) -> str:
    return word[:-1] if word.endswith("s") and not word.endswith("ss") else word


def a(noun: str) -> str:
    return f"{'an' if noun[:1] in 'aeio' else 'a'} {noun}"


def capital(text: str) -> str:
    text = text.strip()
    return text[:1].upper() + text[1:]


def lower(text: str) -> str:
    text = text.strip()
    return text if re.match(r"[A-Z]{2}|I\b", text) else text[:1].lower() + text[1:]


def parse(digits: str) -> tuple[Decimal, int]:
    """The number and its decimal places. A separator before exactly three digits groups thousands."""
    m = re.fullmatch(r"(.*?)(?:[.,](\d{1,2}|\d{4,}))?", digits)
    whole, decimals = re.sub(r"[.,]", "", m[1]), m[2] or ""
    return Decimal(f"{whole}.{decimals or 0}"), len(decimals)


def show(value: Decimal, like: str, places: int) -> str:
    """Written the way the requirement writes numbers."""
    places = max(places, parse(like)[1])
    text = f"{value:,.{places}f}"
    if not re.search(r"\d[.,]\d{3}(?:\D|$)", like):
        text = text.replace(",", "")
        return text.replace(".", ",") if re.search(r",\d{1,2}$", like) else text
    if re.search(r"\d\.\d{3}(?:\D|$)", like):  # 5.000,00
        text = text.translate(str.maketrans(",.", ".,"))
    return text
