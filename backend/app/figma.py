"""The Figma REST API: reading a file and rendering its screens.

Figma limits these calls. View and Collab seats get as few as 20 a month, so an import makes two or three, the
result is stored, and reviews never call Figma.
"""

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx2

from app.agents.design.snapshot import Snapshot, check_count, find_screens, from_figma
from app.config import get_settings
from app.errors import PermanentError

_KEY = re.compile(r"^/(?:file|design|proto)/([A-Za-z0-9]+)(?:/branch/([A-Za-z0-9]+))?(?:/|$)")
_NODE = re.compile(r"^[A-Za-z0-9:;]+$")
_LONGEST_SIDE = 2000


@dataclass
class Link:
    key: str
    node: str | None


def parse_link(url: str) -> Link:
    parts = urlparse(url.strip())
    match = _KEY.match(parts.path)
    host = parts.hostname or ""
    if parts.scheme != "https" or not (host == "figma.com" or host.endswith(".figma.com")) or not match:
        raise PermanentError(
            "This is not a link to a Figma design. It should start with https://www.figma.com/design/"
        )
    node = parse_qs(parts.query).get("node-id", [""])[0].replace("-", ":")
    return Link(match[2] or match[1], node if _NODE.match(node) else None)


def fetch(link: Link, token: str) -> tuple[Snapshot, list[bytes | None]]:
    """The design and one picture per screen, None where Figma could not draw it."""
    with httpx2.Client(
        base_url=get_settings().figma_api_url, headers={"X-Figma-Token": token}, timeout=120
    ) as api:
        ids = [link.node] if link.node else _overview(api, link.key)
        nodes = [
            n for n in _get(api, f"/v1/files/{link.key}/nodes", ids=",".join(ids))["nodes"].values() if n
        ]
        if not nodes:
            raise PermanentError("The part of the file this link points to no longer exists.")
        components, sets = {}, {}
        for n in nodes:
            components |= n.get("components") or {}
            sets |= n.get("componentSets") or {}
        snapshot = from_figma([n["document"] for n in nodes], components, sets)
        # One scale for the whole request, chosen so that the largest screen stays readable but not huge.
        longest = max(max(s.width, s.height) for s in snapshot.screens)
        urls = _get(
            api,
            f"/v1/images/{link.key}",
            ids=",".join(s.id for s in snapshot.screens),
            format="png",
            scale=f"{min(2, max(1, _LONGEST_SIDE / longest)):.2f}",
        )["images"]
    with httpx2.Client(timeout=120, follow_redirects=True) as web:  # without the token: these are plain files
        return snapshot, [_download(web, urls.get(s.id)) for s in snapshot.screens]


def _overview(api: httpx2.Client, key: str) -> list[str]:
    """Which frames a whole file holds, without downloading everything in it."""
    document = _get(api, f"/v1/files/{key}", depth="3")["document"]
    screens = [node["id"] for _, node in find_screens(document)]
    check_count(len(screens))
    sets = [
        n["id"]
        for page in document["children"]
        for n in page.get("children", [])
        if n["type"] == "COMPONENT_SET"
    ]
    return screens + sets[:50]


def _get(api: httpx2.Client, path: str, **params: str) -> dict[str, Any]:
    reply = api.get(path, params=params)
    status = reply.status_code
    if status in (401, 403):
        raise PermanentError(
            "Figma refused the access token. It may have expired, or lack the “File content” read permission. "
            "An owner can replace it on the Designs page."
        )
    if status == 404:
        raise PermanentError(
            "Figma can't find this file, or the account behind the access token can't open it."
        )
    if status == 429:
        raise PermanentError(f"Figma's limit on requests was reached. Try again in {_wait(reply)}.")
    if status == 400:
        raise PermanentError(
            "Figma could not prepare this file. If it is very large, link to one page or section."
        )
    reply.raise_for_status()  # anything else may pass, so the job is tried again
    return reply.json()


def _wait(reply: httpx2.Response) -> str:
    value = reply.headers.get("retry-after", "")
    seconds = int(value) if value.isdigit() else 60
    for size, name in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            count = -(-seconds // size)
            return f"{count} {name}{'' if count == 1 else 's'}"
    return "a minute"


def _download(web: httpx2.Client, url: str | None) -> bytes | None:
    if not url:
        return None
    reply = web.get(url)
    reply.raise_for_status()
    return reply.content
