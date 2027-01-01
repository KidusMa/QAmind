"""The code to look at: from a ZIP file of the project, or the lines that a change adds.

Nothing is ever unpacked to disk or run.
"""

import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath

from app.agents.regression import diff
from app.errors import PermanentError

_MAX_FILES = 20_000
_MAX_FILE = 1_000_000  # characters. Larger files are generated or data.
_MAX_LOCK = 20_000_000
_MAX_TOTAL = 150_000_000
_SKIP = {
    "node_modules", ".git", ".hg", ".svn", "vendor", "dist", "build", "out", "target", "bin", "obj", ".next",
    ".venv", "venv", "env", "site-packages", "__pycache__", ".gradle", ".idea", "coverage", ".tox", ".cache",
}  # fmt: skip
_BINARY = set(
    ".png .jpg .jpeg .gif .webp .ico .bmp .pdf .zip .gz .tar .7z .rar .jar .war .class .dll .exe .so .dylib .pyc .woff "
    ".woff2 .ttf .otf .eot .mp3 .mp4 .webm .mov .avi .bin .dat .db .sqlite .psd .svg .map .lockb".split()
)
LOCKS = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "uv.lock", "poetry.lock", "go.sum", "cargo.lock",
    "gemfile.lock", "composer.lock", "pipfile.lock", "packages.lock.json",
}  # fmt: skip


@dataclass
class SourceFile:
    path: str
    text: str
    numbered: bool = True  # False: only the added lines, so line numbers would be wrong

    @property
    def name(self) -> str:
        return PurePosixPath(self.path).name.lower()

    def place(self, line: int) -> str:
        return f"{self.path}:{line}" if self.numbered else self.path


def from_zip(data: bytes) -> tuple[list[SourceFile], list[str]]:
    files, notes, total, large = [], [], 0, 0
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = [e for e in archive.infolist() if not e.is_dir()]
            wanted = [e for e in entries if _wanted(e.filename)]
            if len(wanted) > _MAX_FILES:
                notes.append(f"The ZIP file has {len(wanted):,} files. QAMind read the first {_MAX_FILES:,}.")
            for e in wanted[:_MAX_FILES]:
                is_lock = PurePosixPath(e.filename).name.lower() in LOCKS
                most = _MAX_LOCK if is_lock else _MAX_FILE
                if e.file_size > most:
                    large += 1
                    continue
                with archive.open(e) as opened:
                    raw = opened.read(most + 1)  # the size in the directory can be a lie
                total += len(raw)
                if total > _MAX_TOTAL:
                    raise PermanentError("The code is too large. Leave out data and generated files.")
                if len(raw) > most or b"\0" in raw[:4000]:
                    continue
                files.append(SourceFile(e.filename.replace("\\", "/"), raw.decode("utf-8", "replace")))
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, OSError, ValueError) as exc:
        raise PermanentError("This ZIP file can't be read. It may be damaged or have a password.") from exc
    except Exception as exc:
        if isinstance(exc, PermanentError):
            raise
        raise PermanentError("This ZIP file can't be read. It may be damaged.") from exc
    if large:
        notes.append(f"{large} files larger than 1 MB were left out.")
    if not files:
        raise PermanentError("There is no code in this ZIP file.")
    return _without_common_folder(files), notes


def _wanted(path: str) -> bool:
    p = PurePosixPath(path.replace("\\", "/"))
    return not (set(p.parts[:-1]) & _SKIP) and p.suffix.lower() not in _BINARY and ".min." not in p.name


def _without_common_folder(files: list[SourceFile]) -> list[SourceFile]:
    """GitHub puts everything in a folder named after the commit. Without it, paths stay the same between scans."""
    tops = {f.path.partition("/")[0] for f in files}
    if len(tops) == 1 and all("/" in f.path for f in files):
        for f in files:
            f.path = f.path.partition("/")[2]
    return files


def from_diff(text: str) -> list[SourceFile]:
    files = []
    for f in diff.parse(text):
        added = "\n".join(line[1:] for line in f.lines if line.startswith("+"))
        if added.strip() and _wanted(f.path):
            files.append(SourceFile(f.path, added, numbered=False))
    return files


def is_test(path: str) -> bool:
    return diff.kind_of(path) == "tests" or bool(
        re.search(r"(^|/)(examples?|samples?|fixtures?|mocks?|docs?)/", path, re.I)
    )
