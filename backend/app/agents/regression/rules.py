"""What can be worked out about a change without a model: how risky it is, and which tests are close to it."""

import math
import re
from collections import Counter, defaultdict
from pathlib import PurePosixPath

from app.agents.regression.diff import File
from app.agents.regression.schema import Area, Candidate, ChangeRisk, Factor, Gap, Level, Planned, Risk

_COMMON = set(
    "a an and are as at be by for from has have if in into is it its no not of on or so that the then this to was "
    "will with app apps src lib main index init core util utils common shared component components page pages "
    "module modules service services model models controller controllers route router routes view views api test "
    "tests def class function const let var return import export default new self null none true false string int "
    "bool number list dict object void public private static final async await type interface else elif while try "
    "catch except raise throw error get set post put patch delete open click fill see button field text heading "
    "py js jsx ts tsx java cs go rb php html css json sql status refuses valid value values".split()
)
_SENSITIVE = {
    "Touches sign-in, sessions or access rights": (
        "auth authentication authorization login logout signin session password permission role token jwt oauth "
        "csrf credential secret crypto encrypt"
    ),
    "Touches money": "payment pay transfer amount price invoice refund balance currency fee charge checkout",
}
_BASE = {"must": 50, "should": 25}
_LEVELS = [(60, "high"), (30, "medium"), (0, "low")]


def words(text: str) -> list[str]:
    """Words of prose, paths and names in code: transferLimit and transfer_limits have the same two."""
    parts = re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+", text)
    result = []
    for part in parts:
        w = part.lower()
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        if len(w) > 2 and w not in _COMMON:
            result.append(w)
    return result


def words_of(files: list[File]) -> dict[str, float]:
    """How much each word stands for the change. Names of files say more than single lines."""
    weights: dict[str, float] = defaultdict(float)
    for f in files:
        if f.kind in {"docs", "tests"}:
            continue
        for w in set(words(f.path)):
            weights[w] += 3
        for w in set(words(" ".join(f.places))):
            weights[w] += 1.5
        for w, n in Counter(words(" ".join(f.changed))).items():
            weights[w] += min(n, 4) * 0.5
    return weights


_PARAMETER = r"(?:[{<:\[$*][^/\s\"'`]*|\d+)"


def _route_match(t: Candidate, changed: list[str]) -> str | None:
    """Whether the change names the operation that a test calls (“same”), or only another one at its address."""
    parts = [p for p in t.path.partition("?")[0].strip("/").split("/") if p]
    fixed = [None if re.search(r"[{}:*]|^\d+$", p) else p for p in parts]
    # Prefixes such as /api/v1 are often set somewhere else.
    while fixed and fixed[0] and re.fullmatch(r"api|rest|v\d+", fixed[0].lower()):
        fixed.pop(0)
    while fixed and fixed[-1] is None:
        fixed.pop()
    if not fixed or fixed[0] is None:
        return None
    ends_open = re.search(r"[{}:*]|^\d+$", parts[-1]) is not None
    pattern = re.compile(
        "/" + "/".join(re.escape(p) if p else _PARAMETER for p in fixed) + r"(?![\w-])(/?)(.?)"
    )
    best = None
    for line in changed:
        for match in pattern.finditer(line):
            goes_on = bool(match[1] and re.match(r"[\w{<:\[$*]", match[2]))
            method = re.search(r"\b(get|post|put|patch|delete)(?=\b|Mapping|\()", line, re.I)
            if goes_on == ends_open and (method is None or method[1].upper() == t.method):
                return "same"
            best = "near"
    return best


def score_tests(files: list[File], tests: list[Candidate]) -> dict[int, tuple[int, list[str]]]:
    """For each test, 0 to 100 and why. History counts as much as words, because it doesn't guess."""
    active = [f for f in files if f.kind not in {"docs", "tests"}]
    if not active:
        return {t.number: (0, []) for t in tests}
    # An address often stands just above the lines that changed.
    changed = [x for f in active for x in [*f.lines, *f.places] if "/" in x]
    weights, paths = words_of(files), {p for f in active for p in (f.path, f.old_path) if p}
    own = {t.number: set(words(f"{t.title} {t.text} {t.path}")) for t in tests}
    spread = Counter(w for ws in own.values() for w in ws)
    rare = {w: math.log(1 + len(tests) / n) for w, n in spread.items()}
    closeness = {n: sum(weights[w] * rare[w] for w in ws if w in weights) for n, ws in own.items()}
    best = max(closeness.values(), default=0)
    sensitive = bool(_sensitive(active))
    result = {}
    for t in tests:
        score, reasons = 0.0, []
        if t.type == "api" and (match := _route_match(t, changed)):
            score += 45 if match == "same" else 10
            what = t.path.partition("?")[0]
            reasons.append(
                f"The change is about {t.method} {what}"
                if match == "same"
                else f"Uses an address close to the change, {what}"
            )
        if closeness[t.number] > 0:
            score += 35 * closeness[t.number] / best
            shared = sorted(own[t.number] & weights.keys(), key=lambda w: -weights[w] * rare[w])[:3]
            reasons.append(f"Shares words with the change: {', '.join(shared)}")
        if again := sorted(paths & set(t.failed_with)):
            score += 40
            reasons.append(f"Failed before when {PurePosixPath(again[0]).name} changed")
        if score:  # the rest only decides between tests that have to do with the change
            if t.open_bugs:
                score += 15
                reasons.append(f"Has an open bug, BUG-{t.open_bugs[0]}")
            recent = t.outcomes[:5]
            if recent and any(o != "passed" for o in recent) and not again:
                score += 10
                reasons.append("Failed in a recent run")
            if t.category == "security" and sensitive:
                score += 10
            score += {"high": 10, "medium": 5}.get(t.priority, 0)
        result[t.number] = (min(round(score), 100), reasons)
    return result


def prioritize(
    tests: list[Candidate], scores: dict[int, tuple[int, list[str]]], risk: Risk, code_changed: bool
) -> list[Planned]:
    """Most relevant first. Between equals, quick tests go first, so that a problem shows early."""
    planned = []
    for t in tests:
        score, reasons = scores[t.number]
        level = next((Level(name) for name, least in _BASE.items() if score >= least), Level.optional)
        main = t.priority == "high" and t.category == "functional"
        if level == Level.optional and code_changed and main and risk.level != "low":
            level, reasons = Level.should, [*reasons, "A main function, checked because the risk isn't low"]
        kept = t.model_dump(include=set(Planned.model_fields))
        planned.append(Planned(**kept, level=level, score=score, reasons=reasons))
    order = list(Level)
    planned.sort(key=lambda p: (order.index(p.level), -p.score, p.duration_ms or 10_000, p.number))
    return planned


def _sensitive(files: list[File]) -> list[str]:
    found = {w for f in files if f.kind != "docs" for w in words(f"{f.path} {' '.join(f.changed)}")}
    return [title for title, names in _SENSITIVE.items() if found & set(names.split())]


def risk_of(
    files: list[File], dependencies: list[dict], tests: list[Candidate], seen: list[ChangeRisk]
) -> Risk:
    """0 to 100 as a sum of named reasons, so that nobody has to take the number on trust."""
    kinds = {f.kind for f in files}
    active = [f for f in files if f.kind not in {"docs", "tests"}]
    factors: list[Factor] = []

    def add(title: str, points: int) -> None:
        factors.append(Factor(title=title, points=points))

    if not active:
        add("Changes only documents or tests", 0)
    else:
        size = sum(f.added + f.removed for f in active)
        points = next((p for limit, p in ((50, 5), (300, 12), (1000, 20)) if size < limit), 28)
        add(f"{size:,} changed line{'' if size == 1 else 's'} in {len(active)} file{'' if len(active) == 1 else 's'}", points)  # fmt: skip
        for title in _sensitive(active):
            add(title, 15)
        if "database" in kinds:
            add("Changes the database", 15)
        if dependencies or "dependencies" in kinds:
            add("Changes packages that the application uses", 10)
        if "code" in kinds and "tests" not in kinds:
            add("Changes code without changing its own tests", 8)
        paths = {f.path for f in active}
        if any(paths & set(t.failed_with) for t in tests):
            add("Earlier changes to the same files made tests fail", 15)
        if len({PurePosixPath(p).parent for p in paths}) > 5:
            add("Spread over many parts of the code", 8)
    left = 40
    for r in sorted(seen, key=lambda r: ["high", "medium", "low"].index(r.severity)):
        points = min({"high": 20, "medium": 10, "low": 3}[r.severity], left)
        left -= points
        if points:
            add(r.title, points)
    score = min(sum(f.points for f in factors), 100)
    return Risk(
        score=score,
        level=next(name for least, name in _LEVELS if score >= least),  # type: ignore[arg-type]
        factors=sorted(factors, key=lambda f: -f.points),
    )


_KINDS = {
    "code": "Application code",
    "database": "Database",
    "dependencies": "Packages",
    "settings": "Settings and deployment",
    "tests": "Automated tests",
    "docs": "Documents",
}


def areas_of(files: list[File]) -> list[Area]:
    result = []
    for kind, name in _KINDS.items():
        if found := [f for f in files if f.kind == kind]:
            added, removed = sum(f.added for f in found), sum(f.removed for f in found)
            result.append(
                Area(
                    name=name,
                    effect=f"{len(found)} file{'' if len(found) == 1 else 's'}, lines added: {added:,}, removed: {removed:,}.",
                    files=[f.path for f in found],
                )
            )  # fmt: skip
    return result


def gaps_of(files: list[File], tests: list[Candidate]) -> list[Gap]:
    """Code files that no test has a word in common with."""
    known = {w for t in tests for w in words(f"{t.title} {t.text} {t.path}")}
    gaps = []
    for f in files:
        name = PurePosixPath(f.path)
        own = set(words(f"{name.parent.name} {name.stem}"))
        if f.kind == "code" and f.status != "deleted" and own and not own & known:
            gaps.append(
                Gap(title=f"Something that uses {name.name}", reason=f"No test seems to be about {f.path}.")
            )
    return gaps[:20]
