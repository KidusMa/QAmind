"""More test cases by fixed rules, next to those that repeat the requirements. For when no model is configured.

They come from three places: sentences that the requirement analysis passes over because they have no “must”, single
acceptance criteria and their conditions, and the checks that testers make for every function of a kind, such as an
upload or a search. The last ones are not in the document. They are marked, so that a person confirms the result.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal

from app.agents.requirements.schema import Report, Section
from app.agents.test_cases import adapt
from app.agents.test_cases.adapt import Fact
from app.agents.test_cases.schema import WrittenCase
from app.agents.test_cases.style import Style, title_key
from app.testing.cases import Category, Datum

MAX_CASES = 400  # for one document, so that a very long one stays readable
COMMON = "A common check for this kind of function. The document doesn’t describe it, so confirm the expected result."

_NOT_A_FEATURE = re.compile(
    r"\b(?:background|introduction|overview|summary|vision|problem|out of scope|non[- ]goals?|goals?|objectives?|open (?:points|questions|issues)|"
    r"glossary|definitions|references|appendix|assumptions|stakeholders|timeline|milestones|roadmap|phases?|revision|"
    r"history|contents|authors?|target users|technology|tech stack|stack|architecture|deployment|success metrics|"
    r"future|market|budget|team)\b",
    re.I,
)
_BULLET = re.compile(r"^\s*(?:[-*•●▪◦]|\d+[.)]|\[[ x]\])\s+")
_SENTENCES = re.compile(r"(?<=[.!?])\s+(?=[A-Z“\"'])")
_LETS = re.compile(
    r"^(?:.{0,80}?\b)(?:allows?|lets?|enables?|permits?)\s+(?P<who>(?:the |an? |all |every )?[a-z-]+(?: (?!to\b)[a-z-]+)?)\s+to\s+(?P<what>[a-z]+ .+)$",
    re.I,
)
_CAN = re.compile(r"\b(?:can|may|can ?not|can[’']t|will)\b", re.I)
_PEOPLE = re.compile(r"^(?P<who>(?:the |all )?(?:[a-z]+ )?(?:users|customers|clients|admins|administrators|managers|agents|operators|members|employees|students|teachers|patients|doctors|guests|visitors|buyers|sellers))\s+(?P<what>[a-z]+ .+)$", re.I)  # fmt: skip
_STATES = re.compile(
    r"^[A-Z“\"\d].*?\b(?:(?:is|are) (?:not |only |always |never |automatically )*(?:\w+ed|sent|shown|held|kept|made|paid|set|hidden|visible|unique|"
    r"optional|mandatory|available)|shows?|displays?|sends?|saves?|stores?|"
    r"receives?|gets?|contains?|includes?|supports?|validates?|checks?|calculates?|generates?|creates?|updates?|deletes?|"
    r"removes?|notif(?:y|ies)|records?|logs?|exports?|imports?|opens?|closes?|expires?|starts?|stops?|appears?|returns?|"
    r"redirects?|requires?|rejects?|accepts?|blocks?|approves?|releases?|locks?|applies|apply|remains?|uploads?|sorts?|"
    r"selects?|enters?|clicks?|submits?)\b",
    re.I,
)
_DURATION = r"(?P<n>\d+(?:[.,]\d+)?)\s*(?P<unit>milliseconds?|ms|seconds?|secs?|minutes?|mins?|hours?|days?|weeks?|months?)\b"
_WITHIN = re.compile(
    rf"\b(?:within|in under|in less than|under|less than|at most|no more than|up to)\s+{_DURATION}", re.I
)
_LAST = re.compile(rf"\b(?:last|past|previous)\s+{_DURATION}", re.I)
_AFTER = re.compile(rf"\b(?:after|for|expires? in)\s+{_DURATION}", re.I)
_TIMES = re.compile(
    r"\bafter (?P<n>\d+) (?P<what>(?:[a-z-]+ ){0,2}(?:attempts|tries|times|failures|errors))\b", re.I
)
_OTHER_ACCOUNT = re.compile(r"\b(?:google|facebook|apple|microsoft|github|sso|single sign|biometric|fingerprint|face|code|otp)\b", re.I)  # fmt: skip
_COUNTED = re.compile(
    r"\b(?:up to|at most|no more than|more than|a maximum of|at least)\s+\d[\d.,]*\s+(?=[a-z]{3})"
)
_QUICK = re.compile(r"m(?:illi)?s|sec|min", re.I)
_LIMIT_NOUN = re.compile(r"\b(?P<noun>limit|maximum|minimum|cap)\b", re.I)
_FOR_EACH = re.compile(
    r"(?P<n>\d(?:[\d.,]*\d)?)\s?(?P<unit>[A-Z]{3}\b|%|characters?|items?|files?|MB|GB)(?:\s+for\s+(?P<whom>an? [^,.;]+?|[^,.;]+?))?(?=,|;|\.?$|\s+and\s)"
)

# What people do, by the kind of checks that belong to it.
_VERBS = {
    "upload": r"upload|attach|import",
    "download": r"download|export|print",
    "sign_in": r"log ?in|sign ?in|authenticate",
    "register": r"register|sign ?up|create an? (?:\w+ )?account",
    "password": r"(?:reset|change|recover) (?:\w+ )?password",
    "remove": r"delete|remove|cancel|archive|deactivate|close",
    "decide": r"approve|reject|confirm|release|review|verify",
    "find": r"search|filter|find|look up|browse",
    "see": r"view|see|track|monitor|check|list|open|read|compare",
    "change": r"edit|update|change|modify|rename|manage|configure|set",
    "enter": r"send|pay|transfer|order|submit|create|add|enter|book|request|apply|make|write|post|buy|purchase|schedule|assign|invite|share|record|save|register|deposit|withdraw|complete|fill|rate|comment",
}
_KIND = {kind: re.compile(rf"^(?:{words})\b", re.I) for kind, words in _VERBS.items()}
_USER_VERB = re.compile(rf"^(?:{'|'.join(_VERBS.values())}|select|choose|receive|scan|invite)\b", re.I)
_OTHER_VERB = re.compile(
    r"^(?:analy[sz]e|detect|identify|extract|validate|calculate|generate|recommend|capture|execute|run|retry|notify|"
    r"store|log|show|display|support|sync|convert|encrypt|mask|block|alert|remind|predict|classify|summari[sz]e|measure|process)\b",
    re.I,
)
_MONEY = re.compile(
    r"\b(?:pay|payments?|transfers?|money|amounts?|price|deposit|withdraw|refunds?|fee)\b", re.I
)


@dataclass
class _Line:
    text: str
    heading: str
    bullet: bool


def write(report: Report, title: str, text: str, style: Style | None) -> tuple[list[WrittenCase], set[str]]:
    """More cases, and the keys of the titles of those that the document doesn't describe."""
    plain = style is None
    style = style or Style.plain()
    items = [i for i in report.items if i.section in {Section.requirements, Section.rules}]
    known = {_same(i.detail or i.title) for i in items} | {_same(p) for i in items for p in i.points}
    stated: list[Fact] = []
    actions: list[tuple[str, str, list[str]]] = []  # who, what, refs
    seen = set()
    for item in items:
        statement = " ".join((item.detail or item.title).split())
        if _same(statement) in seen:
            continue
        seen.add(_same(statement))
        found = adapt.facts(statement, item.points, item.id, style)
        actions += _actions(found, statement, style)
        stated += _criteria(item.points, statement, [item.id], found[0].who, style)
        stated += _times([statement, *item.points], statement, [item.id])
    for line in _lines(text):
        if _same(line.text) in known:
            continue
        known.add(_same(line.text))
        found = _statement(line, style)
        for f in found:
            f.refs = []
        stated += found
        actions += _actions(found, line.text, style)

    common = list(_common_checks(actions))
    if stated or actions or items:
        common += _whole(title, sorted({who for who, _, _ in actions}))
    cases, marked, titles = [], set(), set()
    for fact, usual in [(f, False) for f in stated] + [(f, True) for f in common]:
        case = adapt.case(fact, style)
        key = title_key(case.title)
        if key in titles or len(cases) >= MAX_CASES:
            continue
        titles.add(key)
        if usual:
            marked.add(key)
            if plain or style.describes:
                case = case.model_copy(update={"description": COMMON})
                case = style.tidy(case)
        cases.append(case)
    return cases, marked


def _actions(facts: list[Fact], text: str, style: Style) -> list[tuple[str, str, list[str]]]:
    """Who does what. “Add up to 10 items” is about adding items."""
    found = [(f.who, f.action, f.refs) for f in facts if f.who and f.action]
    if not found and facts and facts[0].category == Category.boundary and _COUNTED.search(text):
        bare = adapt.facts(_COUNTED.sub("", text.rstrip(". ")), [], "", style)
        found = [(f.who, f.action, facts[0].refs) for f in bare if f.who and f.action]
    return found


def _same(text: str) -> str:
    return " ".join(_BULLET.sub("", text).split()).rstrip(". ").casefold()


def _lines(text: str) -> Iterator[_Line]:
    """Sentences, bullets and cells of tables, each with the heading above it. Without parts such as a glossary."""
    heading, skip = "", False
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        bare = re.sub(r"^(?:#+\s*|\d+(?:\.\d+)*[.)]?\s+)", "", line).strip("*_: ")
        words = bare.split()
        titled = line.startswith("#") or (
            not _BULLET.match(raw)
            and len(words) <= 7
            and not line.endswith((".", ";", ","))
            and "|" not in line
            and bare[:1].isupper()
            and not _CAN.search(bare)
        )
        numbered = re.match(r"^\d+(?:\.\d+)*[.)]?\s+[A-Z]", line) and len(words) <= 7 and bare.istitle()
        if titled or numbered:
            heading, skip = bare, bool(_NOT_A_FEATURE.search(bare))
            continue
        if skip:
            continue
        bullet = bool(_BULLET.match(raw))
        cells = [c.strip() for c in line.strip("|").split("|")] if "|" in line else [_BULLET.sub("", line)]
        for cell in cells:
            for sentence in _SENTENCES.split(cell):
                if sentence.strip(" -:"):
                    yield _Line(sentence.strip(), heading, bullet)


def _statement(line: _Line, style: Style) -> list[Fact]:
    """What a sentence without “must” says about the product."""
    text = re.sub(r"^(log|sign)in\b", r"\1 in", line.text.rstrip(". ;"), flags=re.I)
    words = text.split()
    if text.endswith(("?", ":")) or len(words) > 45 or re.search(r"\b(?:TBD|TBC|TODO)\b", text):
        return []
    if re.match(r"\W*(?:given|when|then)\b", text, re.I) and not re.search(r",", text):
        return []  # a line of a scenario that the analysis has already read
    found: list[Fact] = []
    if limits := _amounts(text):
        return limits
    if m := _LETS.match(text):
        who = re.sub(r"^(?:the|an?|all|every)\s+", "", m["who"], flags=re.I)
        found = adapt.facts(f"{adapt.capital(who)} can {m['what']}", [], "", style)
    elif _CAN.search(text) and len(words) >= 4:
        clear = re.sub(r"\b(?:can ?not|can[’']t)\b", "can not", text, flags=re.I)
        found = [] if re.match(r"(?:they|it|this|these|those|you|we)\b", clear, re.I) else adapt.facts(clear, [], "", style)  # fmt: skip
        if re.search(_DURATION, clear) and not adapt.has_limit(_WITHIN.sub("", clear)):  # times are below
            found = [f for f in found if f.category != Category.boundary]
    elif (m := _PEOPLE.match(text)) and _USER_VERB.match(m["what"]):
        found = adapt.facts(f"{m['who']} can {m['what']}", [], "", style)
    elif line.bullet and 2 <= len(words) <= 14 and _USER_VERB.match(text):
        found = adapt.facts(f"Users can {adapt.lower(text)}", [], "", style)
    elif line.bullet and 2 <= len(words) <= 14 and _OTHER_VERB.match(text):
        does = adapt.verb_phrase(adapt.lower(text))
        found = [_plain(f"the application {does}", text, style)]
    elif len(words) >= 4 and _STATES.match(text):
        found = [_plain(adapt.lower(text), text, style)]
    for f in found:
        f.source = line.text
    return found + (_times([text], line.text, []) if found else [])


def _plain(clause: str, source: str, style: Style) -> Fact:
    result = adapt.result(clause, style)
    return Fact(clause, source, Category.functional, "medium", [], steps=[adapt.OPEN_STEP], results=[result])


def _amounts(text: str) -> list[Fact]:
    """“The limit is 3,000 EUR for a personal account and 20,000 EUR for a business account.”"""
    if not (noun := _LIMIT_NOUN.search(text)) or adapt.has_limit(text):
        return []
    lower, facts = noun["noun"].lower() == "minimum", []
    for m in _FOR_EACH.finditer(text[noun.end() :]):
        digits, unit = m["n"], m["unit"]
        number, places = adapt.parse(digits)
        if re.fullmatch(r"[A-Z]{3}", unit) and unit not in {"JPY", "KRW"}:
            places = max(places, 2)
        over = number + Decimal(1).scaleb(-places) * (-1 if lower else 1)
        whom = f" for {m['whom'].strip()}" if m["whom"] else ""
        for value, allowed in ((number, True), (over, False)):
            shown = adapt.show(value, digits, 0 if allowed else places) + ("%" if unit == "%" else f" {unit}")
            side = "exactly at" if allowed else "just below" if lower else "just above"
            facts.append(
                Fact(
                    f"{shown}{whom} is {'accepted' if allowed else 'refused'}, {side} the {noun['noun'].lower()}",
                    text, Category.boundary, "high", [],
                    steps=[f"Use the value {shown}{whom}"],
                    data=[Datum(name="Value", value=shown)],
                    results=[f"{shown} is {'accepted' if allowed else 'refused, and nothing changes'}"],
                )
            )  # fmt: skip
    return facts


def _times(texts: list[str], source: str, refs: list[str]) -> list[Fact]:
    facts = []
    for text in texts:
        if scenario := adapt.GWT.match(text.rstrip(". ")):
            text = adapt.capital(scenario["then"])
        about = f"“{_short(text)}”"
        for m in _WITHIN.finditer(text):
            limit = m[0].lower()
            if _QUICK.match(m["unit"]):
                facts.append(
                    Fact(
                        f"the time in {about} is kept when many people use the product",
                        source, Category.performance, "medium", list(refs),
                        steps=["Have as many people as on a busy day use the product at the same time", f"Do what {about} describes, and measure the time"],
                        data=[Datum(name="Time", value=limit)],
                        results=[f"It is done {limit}"],
                    )
                )  # fmt: skip
            else:
                facts.append(_around(m, about, source, refs))
        facts += [_around(m, about, source, refs) for m in [*_LAST.finditer(text), *_AFTER.finditer(text)]]
        for m in _TIMES.finditer(text):
            n = int(m["n"])
            facts.append(
                Fact(
                    f"{about} happens after {n} {m['what']}, and not after {n - 1}",
                    source, Category.boundary, "high", list(refs),
                    steps=[f"Cause {n - 1} {m['what']}, and look at the result", "Cause one more, and look again"],
                    results=[f"Nothing changes after {n - 1}", f"After {n}, it is as the document says"],
                )
            )  # fmt: skip
    return facts


def _around(m: re.Match, about: str, source: str, refs: list[str]) -> Fact:
    span = f"{m['n']} {m['unit']}"
    return Fact(
        f"{about} holds just before and just after {span}",
        source, Category.boundary, "high", list(refs),
        steps=[f"Do it just before {span} have passed", f"Do it again just after {span} have passed"],
        data=[Datum(name="Time", value=span)],
        results=[f"The result changes at {span}, not earlier or later"],
    )  # fmt: skip


def _criteria(points: list[str], source: str, refs: list[str], who: str, style: Style) -> list[Fact]:
    """A case for each acceptance criterion, and one for each condition that is not met."""
    facts = []
    for point in points:
        text = " ".join(point.split()).rstrip(". ")
        if not (m := adapt.GWT.match(text)):
            if len(text.split()) >= 3 and not re.match(r"\W*(?:given|when|then|and)\b", text, re.I):
                fact = _plain(adapt.lower(adapt.third(text)), text, style)
                fact.refs, fact.who = list(refs), who
                facts.append(fact)
            continue
        conditions = [x.strip() for x in re.split(r",\s*|\s+and\s+", m["given"]) if x.strip()]
        action = adapt.imperative(m["when"])
        refused = f"{adapt.a(who or 'user')} can’t {adapt.lower(action)}"
        for n, condition in enumerate(conditions):
            others = [adapt.state(adapt.third(x), who or "user") for k, x in enumerate(conditions) if k != n]
            missing = adapt.third(condition)
            if re.search(r"\b(?:is|are|has|have)\b", missing):
                missing = adapt.negated(missing)
                clause = f"{refused} when {missing}"
            else:
                clause = f"{refused} without {missing}"
                missing = re.sub(r"^(?:an?|the)\s+", "", missing)
                missing = (
                    f"There is no {missing}"
                    if not missing.startswith("enough")
                    else f"There is not {missing}"
                )
            facts.append(
                Fact(
                    clause, source, Category.negative, "high", list(refs), who,
                    given=[*others, adapt.capital(missing)], steps=[action],
                    results=["It is refused, and nothing changes", "A message says what is missing"],
                )
            )  # fmt: skip
    return facts


def _short(text: str, words: int = 12) -> str:
    parts = text.rstrip(". ").split()
    return " ".join(parts[:words]) + (" …" if len(parts) > words else "")


def _common_checks(actions: list[tuple[str, str, list[str]]]) -> Iterator[Fact]:
    """What testers check for every function of a kind."""
    done = set()
    for who, action, refs in actions:
        action = re.sub(r"^(log|sign)in\b", r"\1 in", action, flags=re.I)
        what = re.split(r",|;|\(|\s+(?:while|so that|because|without|unless|if|when)\s", adapt.the(action))[0]
        what = what.strip().rstrip(".")
        if not 1 < len(what.split()) <= 14 and not _KIND["sign_in"].match(what):
            continue
        if (who, what.lower()) in done:
            continue
        done.add((who, what.lower()))
        a = adapt.a(who)
        kind = next((k for k, words in _KIND.items() if words.match(what)), "")

        def check(clause, category, steps, results, priority="medium", given=(), data=(), refs=refs):
            return Fact(clause, "", category, priority, list(refs), given=list(given), steps=steps, data=list(data), results=results)  # fmt: skip

        do, negative = adapt.capital(what), Category.negative
        refused = "It is refused, and nothing changes"
        if kind in {"enter", "change", "register"}:
            yield check(f"{a} can’t {what} with required data missing", negative, [f"Start to {what}", "Leave everything that is required empty", "Submit it"], [refused, "A message names what is missing"], "high")  # fmt: skip
            yield check(f"{a} can’t {what} with data in the wrong format", negative, [f"Start to {what}", "Enter letters where a number is expected, and an impossible date or address where the form has one", "Submit it"], [refused, "A message says what is wrong"])  # fmt: skip
            yield check(f"very long text and special characters are safe when {a} tries to {what}", Category.boundary, [f"Start to {what}", "Enter 5,000 characters in a text field, then text with accents, emoji and quotation marks", "Submit it"], ["The text is saved exactly, or refused with the longest length that is allowed", "Nothing breaks on the page"], "low")  # fmt: skip
            if kind != "change":
                yield check(f"a double click doesn’t {what} twice", negative, [f"Fill in everything to {what}", "Click the last button twice, quickly"], ["It is done once"], "high")  # fmt: skip
            yield check(f"{a} can stop halfway to {what}, and nothing is saved", Category.functional, [f"Start to {what}", "Cancel, or go back, before the last step"], ["Nothing was changed"])  # fmt: skip
            yield check(f"a lost connection leaves nothing half done when {a} tries to {what}", negative, [f"Fill in everything to {what}", "Turn the network off and submit it", "Turn the network on and look at the result"], ["A message says that it failed", "It is done completely or not at all"])  # fmt: skip
        if kind == "enter" and _MONEY.search(what):
            for value, name in (
                ("0", "zero"),
                ("-1", "a negative amount"),
                ("1.999", "three decimal places"),
            ):
                yield check(f"{a} can’t {what} with {name}", Category.boundary, [f"Start to {what}", f"Enter the amount {value}", "Submit it"], [refused, "A message says which amounts are allowed"], "high", data=[Datum(name="Amount", value=value)])  # fmt: skip
        if kind == "upload":
            for clause, step, result in (
                ("with a type of file that isn’t allowed", "Choose a file of a type that isn’t allowed, such as .exe", "A message names the types that are allowed"),
                ("with an empty file", "Choose a file of 0 bytes", "A message says that the file is empty"),
                ("with a file that is too large", "Choose a file above the largest size [size to be confirmed]", "A message names the largest size"),
                ("with a damaged file", "Choose a file whose content is damaged", "A message says that the file can’t be read"),
            ):  # fmt: skip
                yield check(
                    f"{a} can’t {what} {clause}", negative, [f"Start to {what}", step], [refused, result]
                )
            yield check(f"nothing is left behind when the connection is lost while {a} tries to {what}", negative, [f"Start to {what} with a large file", "Turn the network off before it is finished"], ["A message says that it failed", "No part of the file is kept"])  # fmt: skip
        if kind == "download":
            yield check(f"the file has the same data as the screen after {a} chooses to {what}", Category.functional, [do, "Compare the file with the screen"], ["The file opens, and every value is the same"], "high")  # fmt: skip
            yield check(f"{a} can {what} when there is no data", Category.boundary, [do], ["The file says that there is no data, or a message says so"], "low", given=["There is no data"])  # fmt: skip
        if kind == "sign_in" and not _OTHER_ACCOUNT.search(what):
            for clause, step in (
                ("with a wrong password", "Enter a known account and a wrong password"),
                ("with an unknown account", "Enter an account that doesn’t exist"),
                ("with empty fields", "Leave the account and the password empty"),
            ):
                yield check(f"{a} can’t {what} {clause}", Category.security, [step, "Submit it"], ["Access is refused", "The message doesn’t say whether the account exists"], "high")  # fmt: skip
            yield check(f"many wrong passwords in a row are stopped when {a} tries to {what}", Category.security, ["Enter a wrong password ten times", "Enter the right password"], ["Further attempts are slowed down or blocked [number of attempts to be confirmed]"], "high")  # fmt: skip
            yield check(f"the browser’s Back button shows nothing private after {a} signs out", Category.security, ["Sign in and open a private page", "Sign out", "Use the Back button of the browser"], ["The private page isn’t shown"], "high")  # fmt: skip
        if kind == "register":
            yield check(f"{a} can’t {what} twice with the same email address", negative, [f"{do} with an email address that is already used"], [refused, "A message says what to do instead"], "high")  # fmt: skip
        if kind == "password":
            yield check(f"the old password no longer works after {a} chooses to {what}", Category.security, [do, "Sign in with the old password"], ["Access is refused"], "high")  # fmt: skip
            yield check(f"{a} can’t {what} to a weak password", Category.security, [f"Start to {what}", "Enter 12345678 as the new password"], [refused, "A message names the rules for passwords"], "high")  # fmt: skip
        if kind == "remove":
            yield check(f"{a} is asked before the choice to {what} takes effect", Category.functional, [f"Start to {what}", "Answer no to the question"], ["Nothing was changed"], "high")  # fmt: skip
            yield check(f"{a} can’t {what} a second time", negative, [do, "Do the same again from a second window that was open before"], ["A message says that it is already done", "Nothing else changes"])  # fmt: skip
        if kind == "decide":
            yield check(f"{a} can’t {what} when that was already decided", negative, [do, "Do the same again from a second window that was open before"], ["A message says that it is already done", "The first decision stays"], "high")  # fmt: skip
        if kind == "find":
            yield check(f"a message says so when {a} tries to {what} and nothing matches", negative, [f"{do}, with words that match nothing"], ["A message says that nothing was found", "There is a way back to the whole list"])  # fmt: skip
            if not re.match(r"filter|browse", what, re.I):
                yield check(f"{a} can {what} with part of a word, capitals and accents", Category.functional, [f"{do}, with the first letters only", "Do it again in capitals, and with an accent"], ["The same entries are found [exact rules to be confirmed]"])  # fmt: skip
        if kind == "see":
            yield check(f"{a} sees a helpful page instead of an empty one when they {what} without any data", Category.boundary, [do], ["The page says that there is nothing yet, and what to do next"], "low", given=["There is no data"])  # fmt: skip
        if kind in {"see", "find"}:
            yield check(f"{a} can {what} when there are thousands of entries", Category.performance, [do], ["The first entries appear quickly [time to be confirmed]", "All entries can be reached"], given=["There are thousands of entries"])  # fmt: skip
        if kind and kind not in {"sign_in", "register", "password"}:
            unless = " [unless this is meant to be public]" if kind in {"see", "find"} else ""
            yield check(f"someone who isn’t signed in can’t {what}", Category.security, [f"Sign out, and open the address where {a} can {what}"], [f"Access is refused, or the sign-in page is shown{unless}"], "high")  # fmt: skip
        if kind in {"see", "change", "remove", "download"}:
            yield check(f"{a} can’t {what} with the address of someone else’s data", Category.security, ["Copy the address of an entry of one account", "Sign in with another account and open that address"], ["Access is refused, and nothing about the entry is shown"], "high")  # fmt: skip
        if kind:
            yield check(f"{a} can {what} with a keyboard only", Category.accessibility, [f"{do}, without a mouse", "Look at where the focus is at each step"], ["Everything can be reached and used", "The focus is always visible"])  # fmt: skip
            yield check(f"{a} can {what} on a phone", Category.responsive, ["Open the application on a phone, or in a window 390 pixels wide", do], ["Everything can be read and used without scrolling sideways"])  # fmt: skip


def _whole(title: str, people: list[str]) -> Iterator[Fact]:
    """Checks of the whole subject, once for a document."""
    name = f"“{title}”"
    for clause, category, steps, results in (
        (f"a screen reader says everything that {name} shows", Category.accessibility, ["Turn on a screen reader", "Go through each page and form"], ["Every button, field and message is read out with a name that makes sense"]),
        (f"{name} can be used at 200% zoom", Category.accessibility, ["Set the zoom of the browser to 200%", "Go through each page"], ["Nothing is cut off or covered"]),
        (f"{name} works in Chrome, Edge, Firefox and Safari", Category.compatibility, ["Do the main tasks in each browser"], ["The result is the same in each of them"]),
        (f"{name} works on a tablet, upright and sideways", Category.responsive, ["Do the main tasks on a tablet", "Turn the tablet halfway"], ["Everything stays visible, and what was typed is kept"]),
        (f"dates, numbers and names from other countries are right in {name}", Category.localization, ["Set the device to another language and time zone", "Use names with accents and other scripts", "Look at dates and numbers"], ["Everything is shown and saved correctly"]),
        (f"code typed into the fields of {name} is not run", Category.security, ["Enter <script>alert(1)</script> and ' OR '1'='1 in each field", "Look at every page that shows the text"], ["The text is shown as text or refused", "Nothing is run, and no other data appears"]),
        (f"an expired session in {name} asks for a new sign-in", Category.security, ["Sign in and start a task", "Wait until the session has expired, or delete the cookies", "Go on with the task"], ["A new sign-in is asked for", "No private data is shown before it"]),
        (f"{name} stays quick when many people use it", Category.performance, ["Have as many people as on a busy day do the main tasks"], ["Pages answer as quickly as with one person [time to be confirmed]"]),
    ):  # fmt: skip
        yield Fact(clause, "", category, "medium", [], steps=steps, results=results)
    if len(people) > 1:
        for who in people:
            yield Fact(f"{adapt.a(who)} sees only what belongs to their role in {name}", "", Category.security, "high", [], steps=[f"Sign in as {adapt.a(who)}", "Go through the menu, and open the addresses of pages for other roles"], results=["Only the pages for this role can be opened"])  # fmt: skip
