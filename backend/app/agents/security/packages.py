"""Packages that the application uses, and what is known about them.

The list comes from the project's own files. Known vulnerabilities come from https://osv.dev, which gets the names and
versions of the packages and nothing else, and only when a person chose that for the scan.
"""

import json
import logging
import re
import tomllib
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import quote
from xml.etree import ElementTree

import httpx2

from app.agents.findings import ORDER, Finding
from app.agents.security.source import SourceFile
from app.config import get_settings

log = logging.getLogger(__name__)
_BATCH = 500
_MAX_PACKAGES = 5000
_MAX_DETAILS = 400


@dataclass(frozen=True)
class Package:
    ecosystem: str
    name: str
    version: str
    file: str


def read(files: list[SourceFile]) -> tuple[list[Package], list[Finding], list[str]]:
    """Packages with an exact version, problems with how they are named, and notes."""
    found: list[Package] = []
    problems: list[Finding] = []
    unread: list[str] = []
    folders = defaultdict(set)
    for f in files:
        folders[str(PurePosixPath(f.path).parent)].add(f.name)
    for f in files:
        if not f.numbered:
            continue  # a part of a file can't be read as one
        try:
            found += _packages(f)
        except (ValueError, KeyError, TypeError, AttributeError, ElementTree.ParseError, RecursionError):
            unread.append(f.path)
        problems += _loose(f, folders[str(PurePosixPath(f.path).parent)])
    unique = list(dict.fromkeys(found))
    notes = [f"These files could not be read: {', '.join(unread[:5])}."] if unread else []
    if len(unique) > _MAX_PACKAGES:
        notes.append(f"Only the first {_MAX_PACKAGES:,} of {len(unique):,} packages were looked at.")
    return unique[:_MAX_PACKAGES], problems, notes


def _packages(f: SourceFile) -> list[Package]:
    def of(ecosystem: str, pairs) -> list[Package]:
        return [
            Package(ecosystem, n, str(v).lstrip("v") if ecosystem != "Go" else str(v), f.path)
            for n, v in pairs
            if n and v
        ]

    match f.name:
        case "package-lock.json":
            tree = json.loads(f.text)
            if "packages" in tree:
                pairs = [
                    (p.get("name") or path.rpartition("node_modules/")[2], p.get("version"))
                    for path, p in tree["packages"].items()
                    if path and not p.get("link")
                ]
            else:
                pairs = _npm_tree(tree.get("dependencies") or {})
            return of("npm", pairs)
        case "yarn.lock":
            return of("npm", re.findall(r'(?m)^"?(@?[^@\s",]+)@[^\n]*:\n\s+version:? "?([^"\n]+)', f.text))
        case "pnpm-lock.yaml":
            return of("npm", re.findall(r"(?m)^  '?/?(@?[^@\s'(]+)@(\d[^:('\s]*)", f.text))
        case "uv.lock" | "poetry.lock":
            return of(
                "PyPI", [(p["name"], p.get("version")) for p in tomllib.loads(f.text).get("package", [])]
            )
        case "pipfile.lock":
            tree = json.loads(f.text)
            pairs = [
                (n, p.get("version", "").lstrip("="))
                for k in ("default", "develop")
                for n, p in tree.get(k, {}).items()
            ]
            return of("PyPI", pairs)
        case "cargo.lock":
            return of(
                "crates.io", [(p["name"], p["version"]) for p in tomllib.loads(f.text).get("package", [])]
            )
        case "go.mod":
            return of(
                "Go", re.findall(r"(?m)^\s*(?:require\s+)?([\w.-]+\.[\w./~-]+)\s+v(\d[\w.+-]*)", f.text)
            )
        case "gemfile.lock":
            return of("RubyGems", re.findall(r"(?m)^    ([\w.-]+) \(([\d][\w.]*)", f.text))
        case "composer.lock":
            tree = json.loads(f.text)
            return of(
                "Packagist",
                [(p["name"], p["version"]) for k in ("packages", "packages-dev") for p in tree.get(k) or []],
            )
        case "packages.lock.json":
            tree = json.loads(f.text)
            return of(
                "NuGet", [(n, p.get("resolved")) for t in tree["dependencies"].values() for n, p in t.items()]
            )
        case "pom.xml":
            return of("Maven", _maven(f.text))
    if re.fullmatch(r"requirements[\w.-]*\.txt", f.name):
        return of(
            "PyPI", re.findall(r"(?m)^\s*([A-Za-z0-9][\w.-]*)(?:\[[^\]]*\])?\s*==\s*([\w.!+-]+)", f.text)
        )
    if f.name.endswith((".csproj", "directory.packages.props")):
        return of(
            "NuGet",
            re.findall(r'Package(?:Reference|Version) Include="([\w.-]+)" Version="(\d[\w.-]*)"', f.text),
        )
    if f.name.startswith("build.gradle"):
        pairs = re.findall(r"""["']([\w.-]+:[\w.-]+):(\d[\w.-]*)["']""", f.text)
        return of("Maven", pairs)
    return []


def _npm_tree(tree: dict[str, Any]) -> list[tuple[str, str]]:
    found = []
    for name, p in tree.items():
        found.append((name, p.get("version")))
        found += _npm_tree(p.get("dependencies") or {})
    return found


def _maven(text: str) -> list[tuple[str, str]]:
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ValueError("entities are not needed in a pom.xml, and can be made to use up the memory")
    root = ElementTree.fromstring(re.sub(r'\sxmlns="[^"]+"', "", text, count=1).encode())
    known = {p.tag: (p.text or "").strip() for p in root.findall("./properties/*")}
    known["project.version"] = (root.findtext("version") or "").strip()
    found = []
    for d in root.iter("dependency"):
        version = (d.findtext("version") or "").strip()
        if m := re.fullmatch(r"\$\{([^}]+)\}", version):
            version = known.get(m[1], "")
        if re.match(r"\d", version):
            found.append(
                (
                    f"{(d.findtext('groupId') or '').strip()}:{(d.findtext('artifactId') or '').strip()}",
                    version,
                )
            )
    return found


def _loose(f: SourceFile, beside: set[str]) -> list[Finding]:
    """A build that can get other packages tomorrow than the ones that were tested today."""

    def finding(title: str, detail: str, advice: str, severity="low") -> Finding:
        return Finding(title=title, detail=detail, severity=severity, category="A03", place=f.path,
                       recommendation=advice, weakness="CWE-1357", source="pattern", part="packages")  # fmt: skip

    found = []
    if f.name == "package.json" and '"dependencies"' in f.text:
        if not beside & {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb", "bun.lock"}:
            found.append(finding("No lock file for packages", "Every build may get different versions.",
                                 "Commit the lock file, and build with npm ci."))  # fmt: skip
    if re.fullmatch(r"requirements[\w.-]*\.txt", f.name):
        lines = [x.split("#")[0].strip() for x in f.text.splitlines()]
        loose = [x for x in lines if x and not x.startswith("-") and "==" not in x and " @ " not in x]
        if loose:
            found.append(finding("Packages without an exact version",
                                 f"{len(loose)} have none, such as {loose[0][:80]}. A build may get another version than "
                                 "the one that was tested, and this scan can't look those up.",
                                 "Pin every version with ==, or use a lock file."))  # fmt: skip
    if f.name in {"package.json", "requirements.txt"} and re.search(r"(git\+)?http://|git://", f.text):
        found.append(finding("Package from an address without encryption",
                             "Someone on the network could replace it.", "Use https.", "high"))  # fmt: skip
    return found


# --- Known vulnerabilities --------------------------------------------------------------------------------


def look_up(packages: list[Package]) -> tuple[list[Finding], list[str]]:
    """Ask osv.dev. Raises httpx2.HTTPError when it can't be reached."""
    base, notes = get_settings().osv_url.rstrip("/"), []
    versions = list(dict.fromkeys((p.ecosystem, p.name, p.version) for p in packages))
    ids: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    with httpx2.Client(timeout=30, headers={"User-Agent": "QAMind"}) as http:
        waiting = [(v, None) for v in versions]
        while waiting:
            batch, waiting = waiting[:_BATCH], waiting[_BATCH:]
            queries = [
                {"package": {"ecosystem": e, "name": n}, "version": v}
                | ({"page_token": page} if page else {})
                for (e, n, v), page in batch
            ]
            reply = http.post(f"{base}/v1/querybatch", json={"queries": queries})
            reply.raise_for_status()
            for (version, _), result in zip(batch, reply.json()["results"], strict=True):
                ids[version] += [v["id"] for v in (result or {}).get("vulns") or []]
                if page := (result or {}).get("next_page_token"):
                    waiting.append((version, page))
        wanted = list(dict.fromkeys(i for found in ids.values() for i in found))
        if len(wanted) > _MAX_DETAILS:
            notes.append(f"Details were read for {_MAX_DETAILS} of {len(wanted)} vulnerabilities.")

        def details(vulnerability: str) -> dict[str, Any]:
            try:
                reply = http.get(f"{base}/v1/vulns/{quote(vulnerability, safe='')}")
                reply.raise_for_status()
                return reply.json()
            except (httpx2.HTTPError, ValueError):
                log.warning("no details for %s", vulnerability)
                return {"id": vulnerability}

        with ThreadPoolExecutor(8) as pool:
            known = dict(zip(wanted, pool.map(details, wanted[:_MAX_DETAILS]), strict=False))
    return [f for v, found in ids.items() if found and (f := _finding(v, found, known, packages))], notes


def _finding(version, found: list[str], known: dict[str, dict], packages: list[Package]) -> Finding | None:
    ecosystem, name, number = version
    distinct: list[dict[str, Any]] = []
    seen: set[str] = set()
    # GitHub's entries say how severe they are, so they come before others about the same thing.
    for i in sorted(found, key=lambda i: not i.startswith("GHSA")):
        entry = known.get(i) or {"id": i}
        names = {i, *(entry.get("aliases") or [])}
        if entry.get("withdrawn") or names & seen:
            continue
        seen |= names
        distinct.append(entry)
    if not distinct:
        return None
    severities = [_severity(e) for e in distinct]
    rated = [s for s in severities if s]
    worst = min(rated, key=ORDER.index) if rated else "medium"
    fixes = [fix for e in distinct if (fix := _fixed_in(e, name, number))]
    files = list(dict.fromkeys(p.file for p in packages if (p.ecosystem, p.name, p.version) == version))
    titles = [
        f"{next((a for a in e.get('aliases') or [] if a.startswith('CVE')), e['id'])}: "
        f"{e.get('summary') or (e.get('details') or 'no summary')[:120]}"
        for e in distinct
    ]
    many = "a known vulnerability" if len(distinct) == 1 else f"{len(distinct)} known vulnerabilities"
    if fixes:
        best = max(fixes, key=_order)
        some = "" if len(fixes) == len(distinct) else " Some of them have no fixed version yet."
        advice = f"Update it to {best} or later, then run the tests.{some}"
    else:
        advice = "There is no fixed version yet. Read the advisory, and look for another package or a way around it."
    return Finding(
        title=f"{name} {number} has {many}",
        detail="; ".join(titles[:5]) + (f"; and {len(titles) - 5} more" if len(titles) > 5 else "") + "."
        + ("" if rated else " The database doesn't say how severe it is."),
        severity=worst,
        category="A03",
        place=files[0] if files else ecosystem,
        evidence=", ".join(e["id"] for e in distinct[:10]),
        recommendation=advice,
        weakness=next((c for e in distinct for c in (e.get("database_specific") or {}).get("cwe_ids") or []), "CWE-1395"),
        source="advisory",
        part="packages",
        count=len(distinct),
    )  # fmt: skip


def _severity(entry: dict[str, Any]):
    word = str((entry.get("database_specific") or {}).get("severity") or "").lower()
    word = {"moderate": "medium"}.get(word, word)
    return word if word in ORDER else None


def _order(version: str) -> tuple:
    """Good enough to tell which of two versions is later. A release comes after its candidates."""
    main, _, rest = re.split(r"\+", version.lstrip("v"))[0].partition("-")
    numbers = [int(n) for n in re.findall(r"\d+", main)]
    while numbers and numbers[-1] == 0:
        numbers.pop()
    return tuple(numbers), not (rest or re.search(r"\d(a|b|rc|beta|alpha)\d*", main))


def _fixed_in(entry: dict[str, Any], name: str, version: str) -> str | None:
    """The version that ends the range this one is in."""
    mine = _order(version)
    ends = []
    for a in entry.get("affected") or []:
        if (a.get("package") or {}).get("name", "").lower() != name.lower():
            continue
        for r in a.get("ranges") or []:
            if r.get("type") == "GIT":
                continue
            ends += [e["fixed"] for e in r.get("events") or [] if "fixed" in e and _order(e["fixed"]) > mine]
    return min(ends, key=_order, default=None)
