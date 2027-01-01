"""Collect what is known about the failures of a run, and put those together that show the same problem."""

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

from app.testing.script import ApiScript, BrowserScript

_AUTH = {401, 403}


@dataclass
class Failure:
    """One result that did not simply pass."""

    id: str
    number: int
    title: str
    category: str
    outcome: str
    message: str
    script: ApiScript | BrowserScript
    detail: dict[str, Any]
    files: list[str]
    attempts: int = 1
    test_id: str = ""
    priority: str = "medium"
    expected: str = ""
    history: list[str] = field(default_factory=list)  # such as “run 3: passed”, newest first

    @property
    def name(self) -> str:
        return f"TC-{self.number}: {self.title}"

    @property
    def status(self) -> int | None:
        return self.detail.get("response", {}).get("status")

    @property
    def failed_step(self) -> str:
        return next((s["line"] for s in self.detail.get("steps", []) if s["status"] == "failed"), "")

    @property
    def server_errors(self) -> list[dict[str, Any]]:
        return [n for n in self.detail.get("network", []) if n["status"] >= 500]


def place(url: str) -> str:
    """Without the server, the query and ids, so that the same page or operation is recognized."""
    path = re.sub(r"^https?://[^/]+", "", url).partition("?")[0]
    return re.sub(r"/(\d+|[0-9a-f-]{32,36}|\{\{[^}]*\}\})(?=/|$)", "/*", path)


def signature(f: Failure) -> str:
    """The same for failures with the same visible cause, in this run and later ones."""
    if f.outcome == "passed":
        parts: tuple = ("unstable", f.test_id or f.title)
    elif f.outcome == "blocked":
        parts = ("blocked", re.sub(r"\d+", "#", f.message))
    elif isinstance(f.script, ApiScript):
        where = f"{f.script.method} {place(f.script.path)}"
        if (f.status or 0) >= 500:
            parts = ("error", where)
        elif f.script.expect.status and set(f.script.expect.status) <= _AUTH:
            parts = ("sign-in", where)
        else:
            parts = ("api", where, f.test_id or f.title)
    elif f.server_errors:
        parts = ("error", f"{f.server_errors[0]['method']} {place(f.server_errors[0]['url'])}")
    else:
        parts = ("browser", f.failed_step, f.test_id or f.title)
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:32]


def group(failures: list[Failure]) -> list[tuple[str, list[Failure]]]:
    groups: dict[str, list[Failure]] = {}
    for f in failures:
        groups.setdefault(signature(f), []).append(f)
    return list(groups.items())


def as_text(f: Failure) -> str:
    """Everything the runner recorded, for the model. The most telling entries come first where there are many."""
    d = f.detail
    parts = [
        f"<message>\n{f.outcome}: {f.message or 'none'}\nattempts: {f.attempts}"
        + "".join(f"\nearlier attempt: {m}" for m in d.get("earlier", []))
        + "\n</message>"
    ]
    if f.expected:
        parts.append(f"<expected>\n{f.expected}\n</expected>")
    if steps := d.get("steps"):
        lines = [
            f"{n}. [{s['status']}, {s.get('ms', 0)} ms] {s['line']}"
            + (f" -> {s['error']}" if "error" in s else "")
            for n, s in enumerate(steps, 1)
        ]
        parts.append("<steps>\n" + "\n".join(lines) + "\n</steps>")
    if request := d.get("request"):
        parts.append(f"<request>\n{_request(request)}\n</request>")
        parts.append(f"<wanted>\n{json.dumps(f.script.model_dump()['expect'])[:3000]}\n</wanted>")
    if answer := d.get("response"):
        head = "\n".join(f"{k}: {v}" for k, v in answer["headers"].items())
        parts.append(
            f"<answer>\nstatus {answer['status']} in {answer['ms']} ms\n{head[:1500]}\n\n{answer['body'][:5000]}\n</answer>"
        )
    if console := d.get("console"):
        rows = sorted(console, key=lambda m: m["type"] != "error")[:40]
        parts.append(
            "<console>\n" + "\n".join(f"{m['type']}: {m['text'][:500]}" for m in rows) + "\n</console>"
        )
    if network := d.get("network"):
        rows = sorted(network, key=lambda n: 0 < n["status"] < 400)[:40]
        parts.append("<network>\n" + "\n".join(map(_call, rows)) + "\n</network>")
    if page := d.get("page"):
        times = ", ".join(f"{k} {v}" for k, v in page.items() if k.endswith("_ms"))
        parts.append(f"<page>\n{page['url']}\n{page['title']}\n{page['outline'][:6000]}\n</page>")
        parts.append(f"<timing>\n{times}\n</timing>")
    if f.history:
        parts.append("<history>\n" + "\n".join(f.history) + "\n</history>")
    return "\n".join(parts)


def _call(n: dict[str, Any]) -> str:
    return f"{n.get('error') or n['status']} {n['method']} {n['url']}"


def _request(request: dict[str, Any]) -> str:
    head = "\n".join(f"{k}: {v}" for k, v in request["headers"].items())
    body = (
        "" if request["body"] is None else f"\n\n{json.dumps(request['body'], indent=2, ensure_ascii=False)}"
    )
    return f"{request['method']} {request['url']}\n{head}{body}"[:5000]


def logs(f: Failure) -> str:
    """The part of the record that belongs in a bug report."""
    d, parts = f.detail, []
    if request := d.get("request"):
        parts.append(_request(request))
    if answer := d.get("response"):
        parts.append(f"Status {answer['status']} in {answer['ms']} ms\n{answer['body'][:3000]}")
    if errors := [m["text"] for m in d.get("console", []) if m["type"] == "error"]:
        parts.append("Console:\n" + "\n".join(errors[:20]))
    if calls := [n for n in d.get("network", []) if not 0 < n["status"] < 400]:
        parts.append("Network:\n" + "\n".join(map(_call, calls[:20])))
    return "\n\n".join(parts)
