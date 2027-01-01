"""Carry out one test. Used by the runner only, which has Playwright and jsonschema installed.

Nothing here runs code from a test. It also refuses to talk to QAMind's own database and other services, because the
runner can reach them and a tested page must not.
"""

import ipaddress
import json
import re
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import SplitResult, urlencode, urljoin, urlsplit, urlunsplit

import httpx2

from app.config import get_settings
from app.testing.script import ApiScript, BrowserScript, Step, fill_in, variables_in

_STEP_SECONDS = 10
_TEST_SECONDS = 120
_MAX_BODY = 20_000
_MAX_LOG = 200


class Failed(Exception):
    """The application did something else than expected."""


class Blocked(Exception):
    """The test could not be carried out."""


@dataclass
class Result:
    outcome: str
    message: str | None = None
    duration_ms: int = 0
    detail: dict[str, Any] = field(default_factory=dict)
    files: dict[str, Path] = field(default_factory=dict)


@dataclass
class Target:
    app_url: str | None
    api_url: str | None
    variables: dict[str, str]

    def hide(self, value: Any) -> Any:
        """Take the values of variables out of anything that is stored or shown."""
        if isinstance(value, str):
            for name, secret in sorted(self.variables.items(), key=lambda v: -len(v[1])):
                if len(secret) >= 4:
                    value = value.replace(secret, f"{{{{{name}}}}}")
            return value
        if isinstance(value, list):
            return [self.hide(v) for v in value]
        if isinstance(value, dict):
            return {k: self.hide(v) for k, v in value.items()}
        return value


def run(script: BrowserScript | ApiScript, target: Target, folder: Path) -> Result:
    started = time.monotonic()
    missing = sorted(variables_in(script) - target.variables.keys())
    if missing:
        names = ", ".join(missing)
        return Result("blocked", f"Set a value for {names} under “Where tests run”.")
    detail: dict[str, Any] = {}
    files: dict[str, Path] = {}
    try:
        if isinstance(script, ApiScript):
            _run_api(script, target, detail)
        else:
            _run_browser(script, target, folder, detail, files)
        outcome, message = "passed", None
    except Failed as exc:
        outcome, message = "failed", str(exc)
    except Blocked as exc:
        outcome, message = "blocked", str(exc)
    duration = round((time.monotonic() - started) * 1000)
    return Result(outcome, target.hide(message), duration, target.hide(detail), files)


# --- Addresses --------------------------------------------------------------------------------------------


@lru_cache(maxsize=500)
def _addresses(host: str) -> frozenset[str]:
    try:
        return frozenset(a[4][0] for a in socket.getaddrinfo(host, None))
    except OSError:
        return frozenset()


def _own_urls() -> list[SplitResult]:
    s = get_settings()
    return [
        urlsplit(u) for u in (s.database_url, s.redis_url, s.rabbitmq_url, s.qdrant_url, f"//{s.s3_endpoint}")
    ]


def _own_names() -> list[str]:
    names = {p.hostname or "" for p in _own_urls()}
    return sorted(
        n for n in names if n and not any(ipaddress.ip_address(a).is_loopback for a in _addresses(n))
    )


@lru_cache
def _own_services() -> tuple[frozenset[str], frozenset[int]]:
    s, parts = get_settings(), _own_urls()
    ips = {ip for p in parts for ip in _addresses(p.hostname or "")}
    if s.localhost_alias:  # the same services may be published on the computer that Docker runs on
        ips |= _addresses(s.localhost_alias)
    return frozenset(ips), frozenset(p.port for p in parts if p.port)


def is_off_limits(url: str) -> bool:
    parts = urlsplit(url)
    host = _real_host(parts.hostname or "")
    port = parts.port or (443 if parts.scheme in {"https", "wss"} else 80)
    own_ips, own_ports = _own_services()
    for ip in _addresses(host):
        address = ipaddress.ip_address(ip.split("%")[0])
        if address.is_link_local:  # where cloud servers keep their credentials
            return True
        if port in own_ports and (ip in own_ips or address.is_loopback):
            return True
    return False


def _real_host(host: str) -> str:
    alias = get_settings().localhost_alias
    return alias if alias and host in {"localhost", "127.0.0.1", "::1"} else host


def real_address(url: str) -> str:
    """Where to connect to for an address, or an error if it is one of our own services."""
    parts = urlsplit(base_url(url, "the application"))
    host = _real_host(parts.hostname or "")
    netloc = (f"[{host}]" if ":" in host else host) + (f":{parts.port}" if parts.port else "")
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, ""))


def base_url(url: str | None, what: str) -> str:
    if not url:
        raise Blocked(f"Set the address of {what} under “Where tests run”.")
    if is_off_limits(url):
        raise Blocked(f"{url} is one of QAMind's own services, so tests can't use it.")
    return url.rstrip("/")


# --- API --------------------------------------------------------------------------------------------------


@dataclass
class Prepared:
    """A request with its address and variables filled in, ready to send."""

    url: str  # what the runner connects to
    headers: dict[str, str]
    content: bytes | None
    shown: dict[str, Any]  # the same with the address that people know, for the record


def prepare(script: ApiScript, target: Target) -> Prepared:
    base = urlsplit(base_url(target.api_url, "the API"))
    filled = fill_in(script.model_dump(exclude={"expect"}), target.variables)
    path = base.path + filled["path"]
    # Both the address in the settings and the paths in the description may include a prefix such as /api.
    if base.path and (filled["path"] + "/").startswith(base.path + "/"):
        path = filled["path"]
    path, _, inline = path.partition("?")
    query = "&".join(q for q in (inline, urlencode(filled["query"], doseq=True)) if q)
    host = _real_host(base.hostname or "")
    netloc = f"[{host}]" if ":" in host else host
    url = urlunsplit((base.scheme, netloc + (f":{base.port}" if base.port else ""), path, query, ""))
    headers = {"Host": base.netloc.rpartition("@")[2], "User-Agent": "QAMind"} | filled["headers"]
    body = filled["body"]
    content = None
    if body is not None:
        content = (body if isinstance(body, str) else json.dumps(body)).encode()
        if not any(h.lower() == "content-type" for h in headers):
            headers["Content-Type"] = "application/json"
    shown = {
        "method": script.method,
        "url": urlunsplit((base.scheme, base.netloc, path, query, "")),
        "headers": filled["headers"],
        "body": body,
    }
    return Prepared(url, headers, content, shown)


def _run_api(script: ApiScript, target: Target, detail: dict[str, Any]) -> None:
    ready = prepare(script, target)
    url, headers, content = ready.url, ready.headers, ready.content
    detail["request"] = ready.shown
    seen: dict[int, int] = {}
    try:
        with httpx2.Client(timeout=30, follow_redirects=False) as http:
            for _ in range(script.repeat):
                began = time.monotonic()
                reply = http.request(script.method, url, headers=headers, content=content)
                took = round((time.monotonic() - began) * 1000)
                seen[reply.status_code] = seen.get(reply.status_code, 0) + 1
                if script.repeat > 1 and reply.status_code in script.expect.status:
                    break
    except httpx2.TimeoutException:
        raise Failed("There was no answer within 30 seconds.") from None
    except (httpx2.HTTPError, httpx2.InvalidURL, ValueError) as exc:
        raise Blocked(f"The API could not be reached: {exc}") from None
    detail["response"] = {
        "status": reply.status_code,
        "headers": {k: v for k, v in reply.headers.items() if k.lower() != "set-cookie"},
        "body": reply.text[:_MAX_BODY],
        "ms": took,
    }
    if script.repeat > 1:
        detail["statuses"] = {str(k): v for k, v in seen.items()}
    problems = check_reply(script, reply.status_code, reply.content, took)
    if problems:
        raise Failed(" ".join(problems))


def check_reply(script: ApiScript, status: int, content: bytes, took: int) -> list[str]:
    expect, problems = script.expect, []
    if expect.status and status not in expect.status:
        wanted = " or ".join(map(str, expect.status))
        problems.append(f"The status is {status}, not {wanted}.")
    elif not expect.status and status >= 500:
        problems.append(f"The server failed with status {status}.")
    if expect.max_ms and took > expect.max_ms:
        problems.append(f"The answer took {took} ms, longer than {expect.max_ms} ms.")
    if expect.body_schema and not problems:
        try:
            value = json.loads(content)
        except ValueError:
            return ["The answer is not JSON."]
        from jsonschema import Draft202012Validator

        found = sorted(
            Draft202012Validator(expect.body_schema).iter_errors(value), key=lambda e: list(map(str, e.path))
        )
        for error in found[:5]:
            where = "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in error.path).lstrip(".")
            problems.append(f"In {where or 'the answer'}: {error.message[:300]}.")
    return problems


# --- Browser ----------------------------------------------------------------------------------------------


def launch(playwright):
    """A browser that finds the tested application, and none of QAMind's own services."""
    from playwright.sync_api import Error

    alias = get_settings().localhost_alias
    # The page keeps the address people know, so cookies and links work as usual.
    rules = [f"MAP {name} {alias}" for name in ("localhost", "127.0.0.1") if alias]
    # `guard` doesn't see where a redirect leads, so the names of our own services don't exist for the browser.
    rules += [f"MAP {name} ~NOTFOUND" for name in _own_names()]
    try:
        return playwright.chromium.launch(
            args=[f"--host-resolver-rules={', '.join(rules)}"] if rules else [],
            executable_path=get_settings().browser_path,
        )
    except Error as exc:
        raise Blocked(f"The browser did not start: {exc.message.splitlines()[0]}") from None


def _run_browser(
    script: BrowserScript, target: Target, folder: Path, detail: dict[str, Any], files: dict[str, Path]
) -> None:
    from playwright.sync_api import Error, sync_playwright

    base = base_url(target.app_url, "the application")
    steps = detail["steps"] = [{"line": x, "status": "waiting"} for x in script.lines]
    with sync_playwright() as playwright:
        browser = launch(playwright)
        context = browser.new_context(
            viewport={"width": 1280, "height": 800}, record_video_dir=folder, accept_downloads=False
        )
        context.set_default_timeout(_STEP_SECONDS * 1000)
        context.set_default_navigation_timeout(30_000)
        context.route("**/*", guard)
        page = context.new_page()
        _listen(page, detail)
        page.on("dialog", lambda d: d.accept())
        deadline = time.monotonic() + _TEST_SECONDS
        try:
            for step, entry in zip(script.steps, steps, strict=True):
                began = time.monotonic()
                try:
                    if began > deadline:
                        raise Failed(f"The test took longer than {_TEST_SECONDS} seconds.")
                    # A press or click can open another page, and the next step belongs on it.
                    do(step, context.pages[-1], base, target.variables)
                    entry["status"] = "passed"
                except (Failed, Blocked) as exc:
                    entry |= {"status": "failed", "error": str(exc)}
                    raise
                except Error as exc:
                    message = readable(exc.message)
                    entry |= {"status": "failed", "error": message}
                    raise (Blocked if step.action == "open" and "net::ERR" in exc.message else Failed)(
                        message
                    ) from None
                finally:
                    entry["ms"] = round((time.monotonic() - began) * 1000)
        finally:
            try:
                context.pages[-1].screenshot(path=folder / "screenshot.png", timeout=5000)
                files["screenshot.png"] = folder / "screenshot.png"
                detail["page"] = _describe(context.pages[-1])
            except Error:
                pass  # the page may be gone, and the result matters more
            video = page.video
            context.close()  # finishes the video
            browser.close()
            if video and (path := Path(video.path())).exists():
                files["video.webm"] = path


def _describe(page) -> dict[str, Any]:
    """What the page held at the end, for the investigation of a failure."""
    timing = page.evaluate(
        "() => { const t = performance.getEntriesByType('navigation')[0];"
        " return t ? {first_byte_ms: Math.round(t.responseStart), ready_ms: Math.round(t.domContentLoadedEventEnd),"
        " loaded_ms: Math.round(t.loadEventEnd)} : {} }"
    )
    outline = page.locator("body").aria_snapshot(timeout=3000)
    return {"url": page.url, "title": page.title(), "outline": outline[:_MAX_BODY], **timing}


def guard(route) -> None:
    if is_off_limits(route.request.url):
        route.abort("blockedbyclient")
    else:
        route.continue_()


def _listen(page, detail: dict[str, Any]) -> None:
    console: list[dict[str, str]] = []
    network: list[dict[str, Any]] = []
    detail["console"], detail["network"] = console, network

    def add(log: list, entry: dict) -> None:
        if len(log) < _MAX_LOG:
            log.append(entry)

    page.on("console", lambda m: add(console, {"type": m.type, "text": m.text[:1000]}))
    page.on("pageerror", lambda e: add(console, {"type": "error", "text": f"Uncaught: {e.message[:1000]}"}))
    page.on(
        "response",
        lambda r: add(network, {"method": r.request.method, "url": r.url[:500], "status": r.status}),
    )
    page.on(
        "requestfailed",
        lambda r: add(network, {"method": r.method, "url": r.url[:500], "status": 0, "error": r.failure}),
    )


def readable(message: str) -> str:
    first = message.splitlines()[0]
    if "net::ERR" in first:
        return f"The page could not be opened: {first[first.index('net::') + 5 :]}"
    return re.sub(r"^\w+\.\w+: ", "", first)


def do(step: Step, page, base: str, variables: dict[str, str]) -> None:
    name, value = fill_in(step.name, variables), fill_in(step.value, variables)
    match step.action:
        case "open":
            reply = page.goto(urljoin(base + "/", name.lstrip("/")), wait_until="load")
            if reply and reply.status >= 500:
                raise Failed(f"The page answered with status {reply.status}.")
        case "size":
            width, height = name.split("x")
            page.set_viewport_size({"width": int(width), "height": int(height)})
        case "press":
            page.keyboard.press(name)
        case "address":
            _until(page, lambda: name in page.url, lambda: f"The address is {page.url}, without “{name}”.")
        case "see":
            _find(page, step.kind, name)
        case "not_see":
            page.wait_for_timeout(300)  # a message that is about to appear should count
            _until(
                page,
                lambda: _visible(page, step.kind, name) is None,
                lambda: f"The {step.kind} “{name}” is still there.",
            )
        case "click":
            _find(page, step.kind, name).click()
        case "fill":
            _find(page, step.kind, name).fill(value)
        case "choose":
            _find(page, step.kind, name).select_option(label=value)
        case "check":
            _find(page, step.kind, name).check()
        case "uncheck":
            _find(page, step.kind, name).uncheck()


def _until(page, done: Callable[[], bool], message: Callable[[], str]) -> None:
    deadline = time.monotonic() + _STEP_SECONDS
    while not done():
        if time.monotonic() > deadline:
            raise Failed(message())
        page.wait_for_timeout(100)


def _find(page, kind: str, name: str):
    found = None

    def look() -> bool:
        nonlocal found
        found = _visible(page, kind, name)
        return found is not None

    _until(page, look, lambda: f"There is no {kind} “{name}” on the page.")
    return found


def _visible(page, kind: str, name: str):
    """The first visible match, trying the exact name before a part of it."""
    for exact in (True, False):
        match kind:
            case "field":
                options = [
                    page.get_by_label(name, exact=exact),
                    page.get_by_placeholder(name, exact=exact),
                    page.get_by_role("textbox", name=name, exact=exact),
                ]
            case "text":
                options = [page.get_by_text(name, exact=exact)]
            case "testid":
                options = [page.get_by_test_id(name)]
            case "css":
                options = [page.locator(name)]
            case _:
                options = [page.get_by_role(kind, name=name, exact=exact)]
        for option in options:
            first = option.filter(visible=True).first
            if first.count():
                return first
    return None
