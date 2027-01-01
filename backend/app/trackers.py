"""Issue trackers: GitHub Issues, Jira Cloud and Azure DevOps. Read issues, and send bug reports."""

import base64
import html
import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, unquote, urlsplit

import httpx2

from app.errors import PermanentError
from app.models import Tracker, TrackerKind
from app.security import decrypt
from app.testing.execute import is_off_limits

log = logging.getLogger(__name__)

SCHEMES = {"https"}
NAMES = {TrackerKind.github: "GitHub", TrackerKind.jira: "Jira", TrackerKind.azure: "Azure DevOps"}
MAX_ISSUES = 500

# A bug report as (heading, kind, content), where kind is text, list or code.
Section = tuple[str, str, Any]


@dataclass
class Found:
    key: str
    title: str
    body: str
    state: str
    url: str


@dataclass
class Sent:
    key: str
    url: str
    note: str | None = None


def parse_address(kind: TrackerKind, address: str, project: str = "") -> tuple[str, str]:
    """Split what people copy from their browser into the site and the place on it."""
    parts = urlsplit(address.strip())
    if parts.scheme not in SCHEMES or not parts.hostname or parts.username:
        raise PermanentError("Copy the address from your browser. It starts with https://")
    if is_off_limits(address):
        raise PermanentError("This address belongs to QAMind itself.")
    site, folders = f"{parts.scheme}://{parts.netloc}", [unquote(p) for p in parts.path.split("/") if p]
    if kind == TrackerKind.jira:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{1,99}", project):
            raise PermanentError(
                "Give the project key, such as PAY. It is the first part of an issue's number."
            )
        return site, project.upper()
    if len(folders) < 2:
        example = (
            "https://github.com/owner/repository"
            if kind == TrackerKind.github
            else "https://dev.azure.com/organization/project"
        )
        raise PermanentError(f"Give the full address, such as {example}")
    if kind == TrackerKind.github:
        return site, f"{folders[0]}/{folders[1].removesuffix('.git')}"
    return f"{site}/{quote(folders[0])}", folders[1]


# --- Reading and sending ----------------------------------------------------------------------------------


def fetch(tracker: Tracker) -> list[Found]:
    """The issues that changed last."""
    with _Connection(tracker) as c:
        reader = {
            TrackerKind.github: _read_github,
            TrackerKind.jira: _read_jira,
            TrackerKind.azure: _read_azure,
        }[tracker.kind]
        found = []
        for issue in reader(c):
            found.append(issue)
            if len(found) == MAX_ISSUES:
                break
        return found


def send(
    tracker: Tracker,
    title: str,
    severity: str,
    priority: str,
    sections: list[Section],
    files: dict[str, bytes],
) -> Sent:
    with _Connection(tracker) as c:
        if tracker.kind == TrackerKind.github:
            body = {"title": title[:250], "body": to_markdown(sections).replace("@", "@\u200b")[:65_000]}
            made = c.call("POST", f"/repos/{c.place}/issues", json=body)
            note = "GitHub can't receive files this way, so add the screenshot by hand." if files else None
            return Sent(f"#{made['number']}", made["html_url"], note)
        if tracker.kind == TrackerKind.jira:
            fields = {
                "project": {"key": tracker.place},
                "issuetype": {"name": "Bug"},
                "summary": title[:250],
                "description": _adf(sections),
            }
            key = c.call("POST", "/rest/api/3/issue", json={"fields": fields})["key"]
            path = f"/rest/api/3/issue/{key}/attachments"
            note = None
            for name, data in files.items():
                note = _try(lambda n=name, d=data: c.call("POST", path, files={"file": (n, d)})) or note
            return Sent(key, f"{tracker.site}/browse/{key}", note)
        return _send_azure(c, title, severity, priority, sections, files)


def _try(action) -> str | None:
    """The report itself was sent, so a file that can't be added is only worth a note."""
    try:
        action()
    except PermanentError as exc:
        return f"Not every file could be added: {exc}"
    return None


def _send_azure(c, title, severity, priority, sections, files) -> Sent:
    number = {"critical": 1, "high": 2, "medium": 3, "low": 4}[severity]
    values: list[tuple[str, Any]] = [
        ("/fields/System.Title", title[:250]),
        ("/fields/Microsoft.VSTS.TCM.ReproSteps", _html(sections)),
        ("/fields/Microsoft.VSTS.Common.Severity", f"{number} - {severity.capitalize()}"),
        ("/fields/Microsoft.VSTS.Common.Priority", {"high": 1, "medium": 2, "low": 3}[priority]),
    ]
    note = None
    for name, data in files.items():

        def attach(name=name, data=data):
            path = f"/{c.place}/_apis/wit/attachments?fileName={quote(name)}&api-version=7.1"
            made = c.call("POST", path, content=data, headers={"Content-Type": "application/octet-stream"})
            values.append(("/relations/-", {"rel": "AttachedFile", "url": made["url"]}))

        note = _try(attach) or note
    made = c.call(
        "POST",
        f"/{c.place}/_apis/wit/workitems/$Bug?api-version=7.1",
        json=[{"op": "add", "path": p, "value": v} for p, v in values],
        headers={"Content-Type": "application/json-patch+json"},
    )
    return Sent(str(made["id"]), f"{c.tracker.site}/{c.place}/_workitems/edit/{made['id']}", note)


class _Connection:
    def __init__(self, tracker: Tracker):
        token = decrypt(tracker.token)
        if token is None:
            raise PermanentError("The token can't be read any more. Connect the tracker again.")
        self.tracker, self.name = tracker, NAMES[TrackerKind(tracker.kind)]
        self.place = quote(tracker.place)
        base, headers = tracker.site, {"User-Agent": "QAMind", "Accept": "application/json"}
        if tracker.kind == TrackerKind.github:
            base = "https://api.github.com" if base == "https://github.com" else f"{base}/api/v3"
            headers |= {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
        else:
            user = tracker.email if tracker.kind == TrackerKind.jira else ""
            headers["Authorization"] = "Basic " + base64.b64encode(f"{user}:{token}".encode()).decode()
        if tracker.kind == TrackerKind.jira:
            headers["X-Atlassian-Token"] = "no-check"
        if is_off_limits(base):
            raise PermanentError("This address belongs to QAMind itself.")
        self.http = httpx2.Client(base_url=base, headers=headers, timeout=30, follow_redirects=False)

    def __enter__(self) -> "_Connection":
        return self

    def __exit__(self, *_) -> None:
        self.http.close()

    def call(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            reply = self.http.request(method, path, **kwargs)
        except httpx2.HTTPError as exc:
            log.warning("%s: %s", self.name, exc)
            raise PermanentError(f"{self.name} could not be reached. Try again in a moment.") from None
        # Azure answers a bad token with a redirect or a 203 to its sign-in page.
        if reply.status_code in (203, 302, 401):
            raise PermanentError(f"{self.name} refused the token. It may be wrong or expired.")
        if reply.status_code == 403:
            raise PermanentError(
                f"{self.name} does not allow this token to do that, or its limit was reached."
            )
        if reply.status_code == 404:
            raise PermanentError(f"{self.name} doesn't know {self.tracker.place}, or the token can't see it.")
        if reply.status_code >= 300:
            log.warning("%s answered %s: %s", self.name, reply.status_code, reply.text[:1000])
            raise PermanentError(f"{self.name} answered {reply.status_code}. {_reason(reply)}".strip())
        try:
            return reply.json()
        except ValueError:
            raise PermanentError(
                f"{self.name} gave an answer that can't be read. Check the address."
            ) from None


def _reason(reply: httpx2.Response) -> str:
    try:
        data = reply.json()
    except ValueError:
        return ""
    if not isinstance(data, dict):
        return ""
    errors = data.get("errors")
    parts = [data.get("message"), *(data.get("errorMessages") or [])]
    parts += [f"{k}: {v}" for k, v in errors.items()] if isinstance(errors, dict) else []
    return " ".join(str(p) for p in parts if p)[:300]


def _read_github(c: _Connection) -> Iterator[Found]:
    for page in range(1, 20):
        query = {"state": "all", "sort": "updated", "per_page": 100, "page": page}
        issues = c.call("GET", f"/repos/{c.place}/issues", params=query)
        for i in issues:
            if "pull_request" not in i:
                yield Found(f"#{i['number']}", i["title"], i["body"] or "", i["state"], i["html_url"])
        if len(issues) < 100:
            return


def _read_jira(c: _Connection) -> Iterator[Found]:
    query: dict[str, Any] = {
        "jql": f'project = "{c.tracker.place}" order by updated desc',
        "fields": ["summary", "description", "status"],
        "maxResults": 100,
    }
    while True:
        reply = c.call("POST", "/rest/api/3/search/jql", json=query)
        for i in reply["issues"]:
            f = i["fields"]
            text = _adf_text(f.get("description"))
            url = f"{c.tracker.site}/browse/{i['key']}"
            yield Found(i["key"], f["summary"], text, f["status"]["name"], url)
        if not reply.get("nextPageToken") or not reply["issues"]:
            return
        query["nextPageToken"] = reply["nextPageToken"]


def _read_azure(c: _Connection) -> Iterator[Found]:
    wiql = (
        "Select [System.Id] From WorkItems Where [System.TeamProject] = @project "
        "And [System.WorkItemType] = 'Bug' Order By [System.ChangedDate] Desc"
    )
    path = f"/{c.place}/_apis/wit/wiql?$top={MAX_ISSUES}&api-version=7.1"
    ids = [w["id"] for w in c.call("POST", path, json={"query": wiql})["workItems"]]
    fields = ["System.Title", "System.State", "System.Description", "Microsoft.VSTS.TCM.ReproSteps"]
    for start in range(0, len(ids), 200):
        body = {"ids": ids[start : start + 200], "fields": fields, "errorPolicy": "omit"}
        for w in c.call("POST", f"/{c.place}/_apis/wit/workitemsbatch?api-version=7.1", json=body)["value"]:
            if w is None:
                continue
            f = w["fields"]
            text = f.get("Microsoft.VSTS.TCM.ReproSteps") or f.get("System.Description") or ""
            yield Found(
                str(w["id"]),
                f["System.Title"],
                _plain(text),
                f["System.State"],
                f"{c.tracker.site}/{c.place}/_workitems/edit/{w['id']}",
            )


def _plain(markup: str) -> str:
    text = re.sub(r"<(br|/p|/div|/li|/h\d)[^>]*>", "\n", markup, flags=re.I)
    return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()


def _adf_text(node: Any) -> str:
    """The words of a Jira description, which comes as a tree."""
    if not isinstance(node, dict):
        return node if isinstance(node, str) else ""
    text = node.get("text", "") + "".join(_adf_text(n) for n in node.get("content") or [])
    return text + "\n" if node.get("type") in {"paragraph", "heading", "listItem", "codeBlock"} else text


# --- Formats ----------------------------------------------------------------------------------------------


def to_markdown(sections: list[Section]) -> str:
    out = []
    for heading, kind, content in sections:
        out.append(f"## {heading}")
        if kind == "list":
            out.append("\n".join(f"{n}. {x}" for n, x in enumerate(content, 1)))
        elif kind == "code":
            fence = "`" * max(3, 1 + max(map(len, re.findall(r"`+", content)), default=0))
            out.append(f"{fence}\n{content}\n{fence}")
        else:
            out.append(content)
    return "\n\n".join(out) + "\n"


def _html(sections: list[Section]) -> str:
    out = []
    for heading, kind, content in sections:
        out.append(f"<h3>{html.escape(heading)}</h3>")
        if kind == "list":
            out.append("<ol>" + "".join(f"<li>{html.escape(x)}</li>" for x in content) + "</ol>")
        elif kind == "code":
            out.append(f"<pre>{html.escape(content)}</pre>")
        else:
            out.append("<p>" + html.escape(content).replace("\n", "<br>") + "</p>")
    return "".join(out)


def _adf(sections: list[Section]) -> dict[str, Any]:
    def text(value: str) -> list[dict]:
        return [{"type": "text", "text": value}] if value else []

    def paragraph(value: str) -> dict:
        return {"type": "paragraph", "content": text(value)}

    nodes: list[dict] = []
    for heading, kind, content in sections:
        nodes.append({"type": "heading", "attrs": {"level": 3}, "content": text(heading)})
        if kind == "list":
            items = [{"type": "listItem", "content": [paragraph(x)]} for x in content]
            nodes.append({"type": "orderedList", "content": items})
        elif kind == "code":
            nodes.append({"type": "codeBlock", "content": text(content)})
        else:
            nodes += [paragraph(line) for line in content.split("\n") if line.strip()]
    return {"type": "doc", "version": 1, "content": nodes}
