"""Passwords and keys in code. What is found is never stored: only its kind, its place and its first characters."""

import math
import re
from collections import Counter

from app.agents.findings import Finding
from app.agents.security.source import LOCKS, SourceFile, is_test

# Formats that mean one thing only.
_KNOWN = [
    ("Private key", "critical", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY(?: BLOCK)?-----")),
    ("AWS access key", "critical", re.compile(r"\b((?:AKIA|ASIA)[A-Z2-7]{16})\b")),
    ("GitHub token", "critical", re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})\b")),
    ("GitLab token", "critical", re.compile(r"\b(glpat-[\w-]{20,})")),
    ("Slack token", "high", re.compile(r"\b(xox[abeoprs]-[A-Za-z0-9-]{20,})")),
    ("Slack webhook", "medium", re.compile(r"(https://hooks\.slack\.com/services/T\w+/B\w+/\w+)")),
    ("Stripe live key", "critical", re.compile(r"\b([sr]k_live_[A-Za-z0-9]{20,})")),
    ("Google API key", "high", re.compile(r"\b(AIza[\w-]{35})\b")),
    ("Anthropic API key", "critical", re.compile(r"\b(sk-ant-[\w-]{30,})")),
    ("OpenAI API key", "critical", re.compile(r"\b(sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{40,})")),
    ("SendGrid key", "high", re.compile(r"\b(SG\.[\w-]{16,}\.[\w-]{32,})")),
    ("npm token", "critical", re.compile(r"\b(npm_[A-Za-z0-9]{36})\b")),
    ("Azure storage key", "critical", re.compile(r"AccountKey=([A-Za-z0-9+/=]{60,})")),
    ("Password in an address", "high", re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s:/@\"'`<>]+:([^\s:/@\"'`<>]{3,})@[\w.-]+", re.I)),
]  # fmt: skip
_ASSIGNED = re.compile(
    r"""(?ix) \b([\w.-]*(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?key|auth[_-]?token|private[_-]?key
    |client[_-]?secret|token)[\w-]*) ["']? \s* (?::|=>|=|:=) \s* ["'`]([^"'`\s]{8,200})["'`]"""
)
_PLAIN = re.compile(
    r"(?im)^\s*(?:export\s+)?([\w.-]*(?:password|passwd|secret|api_?key|access_?key|token|private_?key)[\w.-]*)"
    r"\s*[=:]\s*([^\s#\"'`]{8,200})\s*$"
)
_PLACEHOLDER = re.compile(
    r"(?i)change.?me|example|your[_-]|placeholder|dummy|xxx|\*\*\*|\.\.\.|<[^>]+>|\$\{|\{\{|\$\(|%\(|^\$|^%|process\.env"
    r"|os\.environ|getenv|insert|replace|to.?do|redacted|^(test|fake|mock|sample|demo)|password$|^password|secret$|^null$"
    r"|^undefined$|^[a-z]+$|^[a-z]+([_.-][a-z]+)+$|^[A-Z_]+$|^https?://|^[./]"
)
_SETTINGS = (".env", ".ini", ".cfg", ".conf", ".properties", ".yml", ".yaml", ".toml")


def _entropy(text: str) -> float:
    return -sum(n / len(text) * math.log2(n / len(text)) for n in Counter(text).values())


def hidden(secret: str) -> str:
    """Enough to find it again, and too little to use it."""
    return f"{secret[:4]}… ({len(secret)} characters)"


def mask(text: str) -> str:
    """The text without its secrets, for a model or a quote."""
    for _, _, pattern in _KNOWN:
        text = pattern.sub(lambda m: m[0].replace(m[1], "[secret]") if m.lastindex else "[secret]", text)
    for pattern in (_ASSIGNED, _PLAIN):
        text = pattern.sub(lambda m: m[0].replace(m[2], "[secret]"), text)
    return text


def find(files: list[SourceFile]) -> list[Finding]:
    found = []
    for f in files:
        if f.name in LOCKS:
            continue
        test = is_test(f.path)
        template = bool(re.search(r"(example|sample|template|dist)$", f.name))
        lines: set[int] = set()

        def add(kind: str, severity: str, at: int, shown: str, f=f, lines=lines, test=test) -> None:
            line = f.text.count("\n", 0, at) + 1
            if line in lines:
                return
            lines.add(line)
            found.append(
                Finding(
                    title=f"{kind} in the code",
                    detail="Anyone who can read the code can use it, also in older versions of the repository."
                    + (" It stands in a test or an example, so it may not be real." if test else ""),
                    severity="low" if test and severity != "critical" else severity,  # type: ignore[arg-type]
                    category="A07",
                    place=f.place(line),
                    evidence=shown,
                    weakness="CWE-798",
                    recommendation="Replace it at the service it belongs to, because removing it from the code is "
                    "not enough. Read the new one from the environment or a secret store.",
                    source="pattern",
                    part="secrets",
                )
            )

        for kind, severity, pattern in _KNOWN:
            for m in pattern.finditer(f.text):
                secret = m[1] if m.lastindex else m[0]
                if kind == "Private key":
                    add(kind, severity, m.start(), "-----BEGIN … PRIVATE KEY-----")
                elif not (kind == "Password in an address" and (_PLACEHOLDER.search(secret) or template)):
                    if not re.search(r"(?i)example|xxxx", secret):
                        add(kind, severity, m.start(), hidden(secret))
        if template:
            continue
        patterns = [_ASSIGNED]
        if f.name.startswith(".env") or f.name.endswith(_SETTINGS):
            patterns.append(_PLAIN)
        for pattern in patterns:
            for m in pattern.finditer(f.text):
                name, value = m[1], m[2]
                if _PLACEHOLDER.search(value) or _entropy(value) < 3 or not re.search(r"\d|[^\w]", value):
                    continue
                add("Password or key", "high", m.start(), f"{name} = {hidden(value)}")
    return found
