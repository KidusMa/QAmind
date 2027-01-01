"""Read a unified diff, as `git diff` and pull requests give it."""

import re
from dataclasses import asdict, dataclass, field
from pathlib import PurePosixPath
from typing import Any

from app.errors import PermanentError

MAX_CHARS = 5_000_000

_HUNK = re.compile(r"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@ ?(.*)")
_SECRET = re.compile(
    r"(^|/)(\.env(\.(?!example|sample|template)[^/]*)?|id_(rsa|ed25519|ecdsa)|[^/]*\.(pem|key|p12|pfx|jks))$"
)
_MANIFESTS = {
    "package.json", "requirements.txt", "pyproject.toml", "pom.xml", "build.gradle", "build.gradle.kts", "go.mod",
    "cargo.toml", "gemfile", "composer.json", "pipfile", "pubspec.yaml", "directory.packages.props",
}  # fmt: skip
_LOCKS = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "uv.lock", "poetry.lock", "go.sum", "cargo.lock",
    "gemfile.lock", "composer.lock", "pipfile.lock",
}  # fmt: skip


@dataclass
class File:
    path: str
    old_path: str | None = None
    status: str = "changed"  # added, deleted, renamed or changed
    kind: str = "code"
    added: int = 0
    removed: int = 0
    # With their + or -, or a space for the unchanged lines around them, and the names of the functions they are in.
    lines: list[str] = field(default_factory=list)
    places: list[str] = field(default_factory=list)

    @property
    def changed(self) -> list[str]:
        return [x for x in self.lines if x[0] in "+-"]

    def summary(self) -> dict[str, Any]:
        """What is kept with the change. The lines stay in the diff."""
        return {k: v for k, v in asdict(self).items() if k not in {"lines", "places"}}


def kind_of(path: str) -> str:
    p = PurePosixPath(path.lower())
    folders, name = set(p.parts[:-1]), p.name
    if name in _MANIFESTS or name in _LOCKS or p.suffix == ".csproj":
        return "dependencies"
    if folders & {"test", "tests", "__tests__", "spec", "specs", "e2e"} or re.search(
        r"(^test_|[._-](test|spec)s?\.)", name
    ):
        return "tests"
    if p.suffix in {".md", ".rst", ".txt", ".adoc"} or name in {"license", "changelog"} or "docs" in folders:
        return "docs"
    if folders & {"migrations", "migration", "alembic", "flyway"} or p.suffix == ".sql":
        return "database"
    if folders & {".github", ".gitlab", "deploy", "helm", "k8s", "terraform"} or (
        p.suffix in {".yml", ".yaml", ".toml", ".ini", ".cfg", ".conf", ".env", ".tf", ".properties"}
        or name.startswith(("dockerfile", ".env", "."))
    ):
        return "settings"
    return "code"


def parse(text: str) -> list[File]:
    files: list[File] = []
    current: File | None = None
    old_left = new_left = (
        0  # lines of the hunk still to come, so that a removed “-- x” isn't taken for a header
    )
    old_name: str | None = None
    for line in text.splitlines():
        if old_left > 0 or new_left > 0:
            assert current is not None
            mark = line[:1]
            if mark == "+":
                new_left, current.added = new_left - 1, current.added + 1
                current.lines.append(line)
                continue
            if mark == "-":
                old_left, current.removed = old_left - 1, current.removed + 1
                current.lines.append(line)
                continue
            if mark in {" ", ""}:
                old_left, new_left = old_left - 1, new_left - 1
                current.lines.append(line or " ")
                continue
            if mark == "\\":
                continue
            old_left = new_left = 0  # cut off: carry on with whatever this line is
        if line.startswith("diff --git "):
            current, old_name = File(_name_in_header(line)), None
            files.append(current)
        elif line.startswith("--- "):
            old_name = _path(line[4:])
        elif line.startswith("+++ "):
            new_name = _path(line[4:])
            if current is None or current.lines or not _started_by_header(files, current, new_name, old_name):
                current = File("")
                files.append(current)
            current.path = new_name or old_name or current.path
            if new_name is None:
                current.status = "deleted"
            elif old_name is None:
                current.status = "added"
        elif current is not None:
            if line.startswith("new file"):
                current.status = "added"
            elif line.startswith("deleted file"):
                current.status = "deleted"
            elif line.startswith("rename from "):
                current.status, current.old_path = "renamed", line[12:].strip('"')
            elif line.startswith("rename to "):
                current.path = line[10:].strip('"')
            elif match := _HUNK.match(line):
                old_left, new_left = (int(n) if n is not None else 1 for n in match.group(1, 2))
                if match[3]:
                    current.places.append(match[3].strip())
    files = [f for f in files if f.path]
    if not files:
        raise PermanentError(
            "This isn't a diff. Paste the output of `git diff`, or choose a file that holds it."
        )
    for f in files:
        f.kind = kind_of(f.path)
        if _SECRET.search(f.path):
            f.lines, f.places = [], []
    return files


def _started_by_header(files: list[File], current: File, new: str | None, old: str | None) -> bool:
    """Whether +++ belongs to the file that a “diff --git” line started, and not to one without such a line."""
    return files[-1] is current and current.path in {new, old}


def _name_in_header(line: str) -> str:
    """From `diff --git a/x b/x`. Both names are the same unless the file was renamed, which has its own lines."""
    rest = line[len("diff --git ") :]
    if rest.startswith('"'):
        return _path(rest.split('" ')[-1].strip('"')) or ""
    half = rest[len(rest) // 2 + 1 :]
    if rest[: len(rest) // 2].partition("/")[2] == half.partition("/")[2]:
        return _path(half) or ""
    return _path(rest.rpartition(" ")[2]) or ""


def _path(name: str) -> str | None:
    name = name.split("\t")[0].strip().strip('"')
    if name == "/dev/null":
        return None
    return name[2:] if name.startswith(("a/", "b/", "i/", "w/", "c/", "o/")) else name


def without_secrets(text: str, files: list[File]) -> str:
    """The diff without the contents of files that usually hold passwords and keys."""
    secret = {f.path for f in files if _SECRET.search(f.path)}
    if not secret:
        return text
    kept, skipping = [], False
    for part in re.split(r"(?m)^(?=diff --git |--- [^\n]*\n\+\+\+ )", text):
        names = {_path(m) for m in re.findall(r"(?m)^(?:---|\+\+\+) (.*)$", part)}
        if part.startswith("diff --git "):
            names.add(_name_in_header(part.partition("\n")[0]))
        skipping = bool(names & secret) or (skipping and not names - {None})
        if skipping:
            if part.startswith("diff --git "):
                kept.append(part.partition("\n")[0] + "\n")
        else:
            kept.append(part)
    return "".join(kept)


# --- Dependencies -----------------------------------------------------------------------------------------

_VERSION = r"[\^~>=<! ]*v?(\d[\w.+-]*)"
_PATTERNS = [
    re.compile(rf'^"(@?[\w./-]+)"\s*:\s*"{_VERSION}"'),  # package.json, composer.json
    re.compile(rf'^"?([A-Za-z][\w.-]*)(?:\[[^\]]*\])?\s*[=~><!]=?\s*"?{_VERSION}'),  # requirements, TOML
    re.compile(rf'^gem "([\w-]+)",\s*"{_VERSION}"'),
    re.compile(r"^(?:require )?([\w-]+\.[\w./-]+) v(\d[\w.+-]*)"),  # go.mod
    re.compile(r'PackageReference Include="([\w.]+)" Version="([\w.-]+)"'),
    re.compile(r"""['"]([\w.-]+:[\w.-]+):(\d[\w.-]*)['"]"""),  # Gradle
]
_NOT_PACKAGES = {"version", "python", "node", "npm", "requires-python", "rust-version", "edition"}


def dependencies(files: list[File]) -> list[dict[str, str | None]]:
    """Packages that were added, removed or moved to another version, from the files that name them."""
    found: dict[tuple[str, str], dict[str, str | None]] = {}
    for f in files:
        if PurePosixPath(f.path.lower()).name not in _MANIFESTS and not f.path.endswith(".csproj"):
            continue
        for line in f.changed:
            for pattern in _PATTERNS:
                if (match := pattern.search(line[1:].strip())) and match[1].lower() not in _NOT_PACKAGES:
                    entry = found.setdefault((f.path, match[1]), {"name": match[1], "old": None, "new": None})
                    entry["new" if line[0] == "+" else "old"] = match[2]
                    break
    return [d for d in found.values() if d["old"] != d["new"]]
