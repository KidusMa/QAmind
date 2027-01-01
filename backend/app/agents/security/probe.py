"""Security checks against the running application, one request after the other.

They look without doing harm: requests that change data are sent only when a person asked for that, nothing is guessed
at length, and no payload does more than show that it was not treated as text.
"""

import base64
import json
import logging
import re
import socket
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import httpx2

from app.agents.findings import Finding, Severity
from app.agents.security.schema import Check
from app.testing import api_cases, execute, openapi
from app.testing.script import ApiScript, fill_in, variables_in

log = logging.getLogger(__name__)
_MAX_REQUESTS = 400
_SECONDS = 180
SECOND_USER = "other_token"
_LOCAL = re.compile(
    r"^(localhost|127\.|\[?::1|host\.docker\.internal$|[^.]+$)|\.(local|internal|test|localhost)$"
)
_SQL_ERRORS = re.compile(
    r"(?i)sql syntax|syntax error at or near|unterminated quoted string|unclosed quotation mark|SQLSTATE\[|ORA-\d{5}"
    r"|sqlite3?\.(?:Operational|Database)Error|near \"[^\"]*\": syntax error|psycopg2?\.|PG::SyntaxError|mysql_fetch"
    r"|com\.mysql\.|org\.postgresql\.util\.PSQLException|System\.Data\.SqlClient"
)
_TRACES = re.compile(
    r"Traceback \(most recent call last\)|^\s+at [\w.$<>]+\([\w.]+(?:\.java|\.kt|\.js|\.ts|\.cs):?\d*|\bat [\w.<>]+ \(/[^)]+:\d+:\d+\)"
    r"|<b>Fatal error</b>|Whitelabel Error Page|Werkzeug Debugger|DEBUG = True|System\.\w+Exception:.* at ",
    re.M | re.S,
)
# Files that must never be public, with what proves that the answer is the real file and not a general page.
_FILES = [
    ("/.env", re.compile(r"(?m)^[A-Z][A-Z0-9_]+\s*=\s*\S"), "critical", "Settings with passwords are public"),
    ("/.git/HEAD", re.compile(r"^ref: refs/"), "high", "The Git repository is public"),
    ("/.git/config", re.compile(r"\[core\]"), "high", "The Git repository is public"),
    ("/actuator/env", re.compile(r"\"propertySources\""), "high", "Spring's settings are public"),
    ("/actuator/heapdump", re.compile(r"^JAVA PROFILE"), "critical", "A copy of the memory is public"),
    ("/server-status", re.compile(r"Apache Server Status"), "medium", "The server's status page is public"),
    ("/phpinfo.php", re.compile(r"<title>phpinfo\(\)"), "medium", "PHP's settings are public"),
    ("/debug/pprof/", re.compile(r"/debug/pprof/"), "medium", "Go's profiler is public"),
]  # fmt: skip
_MARK = "qamind7x"


@dataclass
class Reply:
    status: int
    headers: httpx2.Headers
    text: str
    cookies: list[str] = field(default_factory=list)


class Budget(Exception):
    """Enough was sent."""


@dataclass
class Probe:
    target: execute.Target
    operations: list[openapi.Operation]
    include_changes: bool
    progress: Callable[[dict[str, Any]], None] = lambda _: None
    sent: int = 0
    findings: list[Finding] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def run(self) -> None:
        self.deadline = time.monotonic() + _SECONDS
        with httpx2.Client(timeout=15, follow_redirects=False) as self.http:
            steps = [self._pages, self._transport, self._files, self._cross_origin, self._sign_in, self._tokens,
                     self._other_user, self._input]  # fmt: skip
            for n, step in enumerate(steps):
                try:
                    step()
                except Budget:
                    left = ", ".join(s.__name__.strip("_").replace("_", " ") for s in steps[n:])
                    self.notes.append(f"The checks stopped after {self.sent} requests. Not finished: {left}.")
                    break
        self.findings = [self._clean(f) for f in self.findings]

    def _clean(self, f: Finding) -> Finding:
        """Answers can repeat a token, and it must not be stored."""
        hide = self.target.hide
        return f.model_copy(update={"evidence": hide(f.evidence), "detail": hide(f.detail)})

    # --- Sending ---

    def _send(
        self, script: ApiScript, on_app: bool = False, variables: dict[str, str] | None = None
    ) -> Reply | None:
        if self.sent >= _MAX_REQUESTS or time.monotonic() > self.deadline:
            raise Budget
        base = self.target.app_url if on_app else self.target.api_url
        target = execute.Target(None, base, self.target.variables if variables is None else variables)
        self.progress({"requests": self.sent})
        self.sent += 1
        try:
            ready = execute.prepare(script, target)
            reply = self.http.request(script.method, ready.url, headers=ready.headers, content=ready.content)
        except (httpx2.HTTPError, httpx2.InvalidURL, ValueError, OSError) as exc:
            log.info("probe: no answer to %s %s: %s", script.method, script.path, type(exc).__name__)
            return None
        finally:
            self.http.cookies.clear()  # every request stands alone
        cookies = reply.headers.get_list("set-cookie")
        return Reply(reply.status_code, reply.headers, reply.text[:200_000], cookies)

    def _found(self, title: str, severity: Severity, category: str, weakness: str, place: str, detail: str,
               advice: str, evidence: str = "") -> None:  # fmt: skip
        self.findings.append(
            Finding(title=title, severity=severity, category=category, weakness=weakness, place=place,
                    detail=detail, recommendation=advice, evidence=evidence[:500], source="measured", part="probe")
        )  # fmt: skip

    def _check(self, title: str, category: str, problems: int | None, detail: str) -> None:
        state = "not_checked" if problems is None else "problem" if problems else "ok"
        self.checks.append(Check(title=title, category=category, state=state, detail=detail))  # type: ignore[arg-type]

    # --- The website ---

    def _pages(self) -> None:
        on_app = bool(self.target.app_url)
        reply = self._send(ApiScript(method="GET", path="/"), on_app=on_app)
        if reply is None:
            self._check("Security headers", "A02", None, "The application did not answer.")
            return
        before = len(self.findings)
        place = self.target.app_url or self.target.api_url or ""
        policy = reply.headers.get("content-security-policy", "")
        page = "html" in reply.headers.get("content-type", "")
        missing = []
        if page:
            if not policy:
                missing.append("Content-Security-Policy, which limits what an injected script can do")
            if "x-frame-options" not in reply.headers and "frame-ancestors" not in policy:
                missing.append("X-Frame-Options, which stops other sites from showing this one in a frame")
            if "referrer-policy" not in reply.headers:
                missing.append("Referrer-Policy, which keeps addresses from other sites")
        if reply.headers.get("x-content-type-options", "").lower() != "nosniff":
            missing.append("X-Content-Type-Options, which stops browsers from guessing the type of a file")
        if missing:
            self._found(
                "Security headers are missing", "medium" if page and not policy else "low", "A02", "CWE-693", place,
                f"The answer has no {'; no '.join(missing)}.",
                "Set them in the web server or framework, for every answer. Try a Content-Security-Policy in "
                "report-only mode first.",
            )  # fmt: skip
        for name in ("server", "x-powered-by", "x-aspnet-version"):
            if re.search(r"\d+\.\d", value := reply.headers.get(name, "")):
                self._found(
                    "The server tells its version", "low", "A02", "CWE-200", place,
                    "An attacker can look up which known problems this version has.",
                    f"Turn off the version in the {name} header.", f"{name}: {value}",
                )  # fmt: skip
        self._cookies(reply, place)
        kind = "the first page" if page else "the first answer"
        self._check("Security headers and cookies", "A02", len(self.findings) - before, f"Looked at {kind}.")

    def _cookies(self, reply: Reply, place: str) -> None:
        secure = (self.target.app_url or self.target.api_url or "").startswith("https://")
        for cookie in reply.cookies:
            name, flags = cookie.partition("=")[0].strip(), cookie.lower()
            if not re.search(r"(?i)sess|auth|token|sid|jwt|login", name):
                continue
            missing = [f for f in ("httponly", "samesite") if f not in flags]
            if secure and "secure" not in re.split(r";\s*", flags):
                missing.append("secure")
            if missing:
                names = {"httponly": "HttpOnly", "samesite": "SameSite", "secure": "Secure"}
                self._found(
                    "Session cookie without protection", "medium", "A02", "CWE-1004", f"{place} ({name})",
                    f"The cookie has no {', '.join(names[m] for m in missing)}.",
                    "HttpOnly keeps scripts from reading it, SameSite keeps other sites from using it, and Secure "
                    "keeps it off connections without encryption.",
                )  # fmt: skip

    def _transport(self) -> None:
        addresses = {u for u in (self.target.app_url, self.target.api_url) if u}
        before, far = len(self.findings), []
        for url in sorted(addresses):
            parts = urlsplit(url)
            if _LOCAL.search(parts.hostname or ""):
                continue
            far.append(url)
            if parts.scheme == "http":
                self._found(
                    "The address has no encryption", "high", "A04", "CWE-319", url,
                    "Passwords and tokens can be read on the way.", "Use https, and redirect http to it.",
                )  # fmt: skip
                continue
            reply = self._send(ApiScript(method="GET", path="/"), on_app=url == self.target.app_url)
            if reply and "strict-transport-security" not in reply.headers:
                self._found(
                    "Browsers are not told to stay on https", "low", "A04", "CWE-319", url,
                    "The first visit can be led to an address without encryption.",
                    "Send Strict-Transport-Security, with a short time at first.",
                )  # fmt: skip
            self._certificate(url, parts.hostname or "", parts.port or 443)
        if far:
            self._check("Encryption of the connection", "A04", len(self.findings) - before, ", ".join(far))
        else:
            self._check(
                "Encryption of the connection", "A04", None,
                "This is a test address on your own computer or network. Scan the public address too.",
            )  # fmt: skip

    def _certificate(self, url: str, host: str, port: int) -> None:
        try:
            with socket.create_connection((host, port), timeout=10) as plain:
                with ssl.create_default_context().wrap_socket(plain, server_hostname=host) as secure:
                    ends = ssl.cert_time_to_seconds(secure.getpeercert()["notAfter"])  # type: ignore[index, arg-type]
        except (OSError, KeyError, TypeError, ValueError):
            return  # a proxy may be the only way out, and a wrong certificate already failed above
        days = (datetime.fromtimestamp(ends, UTC) - datetime.now(UTC)).days
        if days < 21:
            self._found(
                "The certificate ends soon", "medium", "A04", "CWE-298", url, f"It ends in {days} days.",
                "Renew it, and let it renew by itself.",
            )  # fmt: skip

    def _files(self) -> None:
        bases = [(True, self.target.app_url)] if self.target.app_url else [(False, self.target.api_url)]
        before = len(self.findings)
        titles = set()
        for on_app, base in bases:
            for path, proof, severity, title in _FILES:
                reply = self._send(ApiScript(method="GET", path=path), on_app=on_app)
                html = reply is not None and "<html" in reply.text[:500].lower()
                if reply is None or reply.status != 200 or not proof.search(reply.text) or title in titles:
                    continue
                if html and path in ("/.env", "/.git/HEAD", "/.git/config"):
                    continue
                titles.add(title)
                self._found(
                    title, severity, "A02", "CWE-538", f"{base}{path}",  # type: ignore[arg-type]
                    "Anyone can open it without signing in.",
                    "Block it in the web server, and replace every password that was in it.",
                )  # fmt: skip
        self._check(
            "Files that must not be public",
            "A02",
            len(self.findings) - before,
            f"Tried {len(_FILES)} addresses.",
        )

    # --- The API ---

    def _script(self, operation: openapi.Operation) -> ApiScript | None:
        """A valid request, if all of its variables have a value."""
        if operation.method not in ("GET", "HEAD") and not self.include_changes:
            return None
        cases = api_cases.cases_for(operation)
        script = cases[0].script if cases else None
        if script is None or variables_in(script) - self.target.variables.keys():
            return None
        return script

    def _protected(self) -> list[tuple[openapi.Operation, ApiScript]]:
        return [(o, s) for o in self.operations if o.auth and (s := self._script(o))]

    def _cross_origin(self) -> None:
        origin = "https://qamind.invalid"
        scripts = [s for o in self.operations if o.method == "GET" and (s := self._script(o))][:3]
        scripts = scripts or [ApiScript(method="GET", path="/")]
        before = len(self.findings)
        for script in scripts:
            asked = script.model_copy(update={"headers": {**script.headers, "Origin": origin}})
            reply = self._send(asked, on_app=not self.target.api_url)
            if reply is None:
                continue
            allowed = reply.headers.get("access-control-allow-origin", "")
            cookies = reply.headers.get("access-control-allow-credentials", "").lower() == "true"
            if allowed == origin and cookies:
                self._found(
                    "Any website can read data of signed-in people", "high", "A02", "CWE-942",
                    f"{script.method} {script.path}",
                    "The answer allows every website that asks, together with the cookies of the visitor.",
                    "Compare the Origin header with a list of your own websites.",
                    f"Access-Control-Allow-Origin: {allowed}",
                )  # fmt: skip
                break
        self._check(
            "Access from other websites",
            "A02",
            len(self.findings) - before,
            f"Tried {len(scripts)} requests.",
        )

    def _bare(self, script: ApiScript, operation: openapi.Operation) -> ApiScript:
        names = {h.lower() for h in operation.auth}
        headers = {k: v for k, v in script.headers.items() if k.lower() not in names}
        return script.model_copy(update={"headers": headers})

    def _sign_in(self) -> None:
        described = [o for o in self.operations if o.auth]
        if not described:
            detail = (
                "The API description names no request that needs a sign-in."
                if self.operations
                else "Add the API description under Documents, so that QAMind knows what needs a sign-in."
            )
            self._check("Sign-in is required", "A01", None, detail)
            return
        ready = self._protected()
        before, answered = len(self.findings), 0
        for operation, script in ready:
            reply = self._send(self._bare(script, operation))
            if reply is None:
                continue
            answered += 1
            if 200 <= reply.status < 300:
                self._found(
                    "Data without signing in", "critical", "A01", "CWE-306", operation.name,
                    "The API description says that this needs a sign-in, but it answers anyone.",
                    "Check the sign-in in one place for every address, and make exceptions by name.",
                    f"Status {reply.status} without credentials",
                )  # fmt: skip
        left = len(described) - len(ready)
        detail = f"Tried {answered} of {len(described)} requests that need a sign-in."
        if left:
            detail += " The others change data or miss a variable."
        self._check("Sign-in is required", "A01", len(self.findings) - before if answered else None, detail)

    def _tokens(self) -> None:
        ready = [(o, s) for o, s in self._protected() if o.name not in self._open()]
        token = self.target.variables.get("token", "")
        if not ready:
            self._check(
                "Wrong tokens are refused", "A07", None, "No request that needs a sign-in could be tried."
            )
            return
        before, tried = len(self.findings), 0
        for operation, script in ready[:10]:
            wrong = {name: f"{value}-not-valid" for name, value in self.target.variables.items()}
            asked = script.model_copy(
                update={
                    "headers": {
                        k: fill_in(v, wrong) if k in operation.auth else v for k, v in script.headers.items()
                    }
                }
            )
            reply = self._send(asked)
            tried += reply is not None
            if reply and 200 <= reply.status < 300:
                self._found(
                    "A wrong token is accepted", "critical", "A07", "CWE-287", operation.name,
                    "The request had a token that was never given out, and got data.",
                    "Check the token on every request, not only that there is one.",
                    f"Status {reply.status} with a wrong token",
                )  # fmt: skip
        if claims := _claims(token):
            tried += self._forged(token, claims, ready[0])
        self._check("Wrong tokens are refused", "A07", len(self.findings) - before if tried else None,
                    f"Tried {tried} requests.")  # fmt: skip

    def _forged(self, token: str, claims: dict[str, Any], one: tuple[openapi.Operation, ApiScript]) -> int:
        operation, script = one
        if "exp" not in claims:
            self._found(
                "Tokens never end", "medium", "A07", "CWE-613", "The variable token",
                "The token has no end (exp), so a stolen one works forever.", "Give tokens a short life.",
            )  # fmt: skip
        head, body, signature = token.split(".")
        plain = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').decode().rstrip("=")
        flipped = ("A" if signature[:1] != "A" else "B") + signature[1:]
        sent = 0
        for title, forged in (
            ("without a signature", f"{plain}.{body}."),
            ("with a wrong signature", f"{head}.{body}.{flipped}"),
        ):
            reply = self._send(script, variables=self.target.variables | {"token": forged})
            sent += 1
            if reply and 200 <= reply.status < 300:
                self._found(
                    f"A token {title} is accepted", "critical", "A07", "CWE-347", operation.name,
                    "Anyone can write a token for any account.",
                    "Check the signature, and accept only the algorithm that you sign with.",
                )  # fmt: skip
        return sent

    def _open(self) -> set[str]:
        return {f.place for f in self.findings if f.title == "Data without signing in"}

    def _other_user(self) -> None:
        title = "People can't open the data of others"
        other = self.target.variables.get(SECOND_USER)
        objects = [
            (o, s) for o, s in self._protected()
            if o.method == "GET" and "{" in o.path and o.name not in self._open()
        ]  # fmt: skip
        if not other or not objects:
            why = (
                f"Add a variable {SECOND_USER} with the token of a second test account, and QAMind tries to open the "
                "first account's data with it."
                if not other
                else "No request that opens one object could be tried."
            )
            self._check(title, "A01", None, why)
            return
        before, tried = len(self.findings), 0
        for operation, script in objects[:20]:
            mine = self._send(script)
            theirs = self._send(script, variables=self.target.variables | {"token": other})
            if not mine or not theirs or mine.status >= 300:
                continue
            tried += 1
            if theirs.status < 300 and theirs.text == mine.text and mine.text.strip() not in ("", "[]", "{}"):
                self._found(
                    "One account can open the data of another", "critical", "A01", "CWE-639", operation.name,
                    "The second test account got the same data as the first.",
                    "Ask the database for the object together with its owner. If this data is for everyone, mark this "
                    "finding as wrong.",
                )  # fmt: skip
        self._check(
            title, "A01", len(self.findings) - before if tried else None, f"Compared {tried} requests."
        )

    def _input(self) -> None:
        """Values that show whether input is treated as text."""
        places = []
        for operation in self.operations:
            if operation.method == "GET" and (script := self._script(operation)):
                places += [(operation, script, p.name) for p in operation.parameters if p.place == "query"]
                places += [
                    (operation, script, name)
                    for name in script.query
                    if (operation, script, name) not in places
                ]
        tried, before = 0, len(self.findings)
        for operation, script, name in places[:40]:
            place = f"{operation.name}, {name}"
            usual = self._send(script)
            if usual is None or usual.status >= 500:
                continue  # it fails with good values too, which is for the other tests to find
            for kind, value in (
                ("sql", f"{_MARK}'\""),
                ("html", f"<{_MARK}>\"'"),
                ("path", "../../../../../../etc/passwd"),
            ):
                asked = script.model_copy(update={"query": {**script.query, name: value}})
                reply = self._send(asked)
                if reply is None:
                    continue
                tried += 1
                if self._judge_input(kind, value, reply, place):
                    break
        if not places:
            self._bad_path()
            detail = (
                "The API description names no request with search values."
                if self.operations
                else "There is no API description."
            )
            self._check("Input is treated as text", "A05", None, detail)
            return
        self._bad_path()
        problems = [f for f in self.findings[before:] if f.category == "A05"]
        detail = f"Tried {tried} values in {len(places[:40])} places."
        self._check("Input is treated as text", "A05", len(problems) if tried else None, detail)

    def _judge_input(self, kind: str, value: str, reply: Reply, place: str) -> bool:
        if m := _SQL_ERRORS.search(reply.text):
            self._found(
                "Input reaches the database as SQL", "critical", "A05", "CWE-89", place,
                "A quote in the value caused an error of the database.",
                "Pass values as parameters, never as part of the query's text.", m[0],
            )  # fmt: skip
            return True
        if (
            kind == "html"
            and value[: len(_MARK) + 2] in reply.text
            and "html" in reply.headers.get("content-type", "")
        ):
            self._found(
                "Input is shown without escaping", "high", "A05", "CWE-79", place,
                "HTML in the value became part of the page, so a link can run a script in the visitor's browser.",
                "Let the template escape every value.",
            )  # fmt: skip
            return True
        if kind == "path" and re.search(r"(?m)^root:[^:\n]*:0:0:", reply.text):
            self._found(
                "Files of the server can be read", "critical", "A05", "CWE-22", place,
                "A path with ../ returned a system file.",
                "Take only the name of the file, and check that the path stays in your folder.",
            )  # fmt: skip
            return True
        self._trace(reply, place)
        if reply.status >= 500:
            self._found(
                "Unexpected input causes a server error", "medium", "A10", "CWE-20", place,
                f"The answer was status {reply.status}, instead of a message about the wrong value.",
                "Check values before using them, and answer 400 or 422.", f"Value: {value}",
            )  # fmt: skip
            return True
        return False

    def _bad_path(self) -> None:
        """An address that doesn't exist, and a body that is not JSON: do errors tell too much?"""
        paths = [ApiScript(method="GET", path=f"/{_MARK}/%00")]
        if self.include_changes:
            posts = [s for o in self.operations if o.method == "POST" and (s := self._script(o))]
            paths += [s.model_copy(update={"body": '{"' + _MARK}) for s in posts[:3]]
        answered = 0
        for script in paths:
            if reply := self._send(script, on_app=not self.target.api_url):
                answered += 1
                self._trace(reply, f"{script.method} {script.path}")
        # The checks of input before this one count too, because they also cause errors.
        problems = sum(f.category == "A10" for f in self.findings)
        self._check("Errors don't show how it is built", "A10", problems if answered or problems else None,
                    f"Looked at the answers to {answered} broken requests.")  # fmt: skip

    def _trace(self, reply: Reply, place: str) -> None:
        if (m := _TRACES.search(reply.text)) and not any(f.weakness == "CWE-209" for f in self.findings):
            self._found(
                "Errors show how the application is built", "medium", "A10", "CWE-209", place,
                "The answer holds a stack trace or a debug page.",
                "Turn off debug mode, write details to the log, and send a general message.", m[0][:200],
            )  # fmt: skip


def _claims(token: str) -> dict[str, Any] | None:
    """What a JSON Web Token says, if this is one."""
    parts = token.split(".")
    if len(parts) != 3 or not parts[2]:
        return None
    try:
        head, body = (json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4))) for p in parts[:2])
    except (ValueError, UnicodeDecodeError):
        return None
    return body if isinstance(body, dict) and isinstance(head, dict) and "alg" in head else None
