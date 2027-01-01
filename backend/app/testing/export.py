"""Turn saved tests into files that run without QAMind."""

import csv
import io
import json
import pprint
import re
import textwrap
from collections.abc import Callable
from typing import Any

from app.models import TestCase
from app.testing.script import ApiScript, BrowserScript, Step

Pair = tuple[TestCase, Any]


def api_tests(cases: list[TestCase]) -> list[tuple[TestCase, ApiScript]]:
    return [(c, ApiScript(**c.script)) for c in cases if c.script and c.script["type"] == "api"]


def browser_tests(cases: list[TestCase]) -> list[tuple[TestCase, BrowserScript]]:
    return [(c, BrowserScript(**c.script)) for c in cases if c.script and c.script["type"] == "browser"]


def _comment(text: str) -> str:
    """One line that can't end a comment or a string early."""
    return " ".join(text.split()).replace("*/", "* /").replace("\\", "/").replace('"', "'")


def _function(case: TestCase) -> str:
    words = re.sub(r"[^a-z0-9]+", "_", case.title.lower()).strip("_")
    return f"test_{case.number}_{words[:70]}".rstrip("_")


def _python(value: Any, indent: int = 4) -> str:
    text = pprint.pformat(value, width=100, sort_dicts=False)
    return textwrap.indent(text, " " * indent).lstrip()


# --- pytest -----------------------------------------------------------------------------------------------

_PYTEST_HEAD = '''"""API tests written by QAMind.

Install: pip install pytest httpx jsonschema
Run:     API_URL=https://test.example.com QA_TOKEN=... pytest {file}

A value such as {{{{token}}}} is read from the environment variable QA_TOKEN.
"""

import json
import os
import re

import httpx
import jsonschema

API_URL = os.environ["API_URL"].rstrip("/")


def fill(value):
    if isinstance(value, str):
        return re.sub(r"\\{{\\{{\\s*([\\w-]+)\\s*\\}}\\}}", lambda m: os.environ["QA_" + m[1].upper().replace("-", "_")], value)
    if isinstance(value, list):
        return [fill(v) for v in value]
    if isinstance(value, dict):
        return {{k: fill(v) for k, v in value.items()}}
    return value


def send(method, path, query=None, headers=None, body=None):
    content = None if body is None else json.dumps(fill(body))
    headers = {{"Content-Type": "application/json", **fill(headers or {{}})}}
    url = API_URL + fill(path)
    return httpx.request(method, url, params=fill(query) or None, headers=headers, content=content, timeout=30)
'''


def pytest_file(cases: list[TestCase]) -> str:
    out = [_PYTEST_HEAD.format(file="test_api.py")]
    for case, s in api_tests(cases):
        arguments = [repr(s.method), repr(s.path)]
        arguments += [f"{k}={_python(v, 8)}" for k, v in (("query", s.query), ("headers", s.headers)) if v]
        if s.body is not None:
            arguments.append(f"body={_python(s.body, 8)}")
        call = "send(\n        " + ",\n        ".join(arguments) + ",\n    )"
        lines = [f"def {_function(case)}():", f'    """{_comment(case.title)}"""']
        if s.repeat > 1:
            lines.append(f"    statuses = {{{call}.status_code for _ in range({s.repeat})}}")
            lines.append(f"    assert statuses & {set(s.expect.status)!r}, statuses")
        else:
            lines.append(f"    reply = {call}")
            wanted = (
                f"reply.status_code in {s.expect.status}" if s.expect.status else "reply.status_code < 500"
            )
            lines.append(f"    assert {wanted}, reply.text")
            if s.expect.max_ms:
                lines.append(f"    assert reply.elapsed.total_seconds() * 1000 <= {s.expect.max_ms}")
            if s.expect.body_schema:
                lines.append(f"    jsonschema.validate(reply.json(), {_python(s.expect.body_schema)})")
        out.append("\n".join(lines))
    return "\n\n\n".join(x.strip("\n") for x in out) + "\n"


# --- REST Assured -----------------------------------------------------------------------------------------

_JAVA_HEAD = """\
import static io.restassured.RestAssured.given;
import static org.hamcrest.Matchers.*;
import static org.junit.jupiter.api.Assertions.assertTrue;

import io.restassured.module.jsv.JsonSchemaValidator;
import io.restassured.specification.RequestSpecification;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

/**
 * API tests written by QAMind.
 *
 * Needs JUnit 5, io.rest-assured:rest-assured and io.rest-assured:json-schema-validator.
 * Set the environment variable API_URL. A value such as {{token}} is read from QA_TOKEN.
 */
class ApiTest {

    private static String fill(String value) {
        return Pattern.compile("\\\\{\\\\{\\\\s*([\\\\w-]+)\\\\s*}}").matcher(value).replaceAll(m -> {
            String name = "QA_" + m.group(1).toUpperCase().replace("-", "_");
            String found = System.getenv(name);
            if (found == null) throw new IllegalStateException("Set the environment variable " + name);
            return Matcher.quoteReplacement(found);
        });
    }

    private static RequestSpecification request() {
        return given().baseUri(System.getenv("API_URL")).contentType("application/json").redirects().follow(false);
    }
"""


def _java(text: str) -> str:
    escaped = json.dumps(text)  # same escapes as Java for everything JSON escapes
    # A class file can't hold a string literal above 64 KB.
    if len(escaped) < 60_000:
        return escaped
    return " + ".join(f"new String({json.dumps(text[i : i + 9_000])})" for i in range(0, len(text), 9_000))


def rest_assured_file(cases: list[TestCase]) -> str:
    out = [_JAVA_HEAD]
    for case, s in api_tests(cases):
        name = "".join(w.capitalize() for w in _function(case).split("_"))
        spec = ["request()"]
        spec += [f".header({_java(k)}, fill({_java(v)}))" for k, v in s.headers.items()]
        for key, value in s.query.items():
            text = value if isinstance(value, str) else json.dumps(value)
            spec.append(f".queryParam({_java(key)}, fill({_java(text)}))")
        if s.body is not None:
            body = s.body if isinstance(s.body, str) else json.dumps(s.body, ensure_ascii=False)
            spec.append(f".body(fill({_java(body)}))")
        send = f'.when().request("{s.method}", fill({_java(s.path)}))'
        statuses = ", ".join(map(str, s.expect.status))
        lines = [
            "    @Test",
            f"    @DisplayName({_java(case.title)})",
            f"    void {name[0].lower()}{name[1:]}() {{",
        ]
        if s.repeat > 1:
            lines += [
                "        boolean seen = false;",
                f"        for (int i = 0; i < {s.repeat} && !seen; i++) {{",
                f"            int status = {''.join(spec)}{send}.statusCode();",
                f"            seen = java.util.List.of({statuses}).contains(status);",
                "        }",
                "        assertTrue(seen);",
            ]
        else:
            wanted = (
                f"anyOf({', '.join(f'is({x})' for x in s.expect.status)})"
                if s.expect.status
                else "lessThan(500)"
            )
            checks = [f".then().statusCode({wanted})"]
            if s.expect.max_ms:
                checks.append(f".time(lessThanOrEqualTo({s.expect.max_ms}L))")
            if s.expect.body_schema:
                schema = json.dumps(_draft4(s.expect.body_schema), ensure_ascii=False)
                checks.append(f".body(JsonSchemaValidator.matchesJsonSchema({_java(schema)}))")
            lines.append("        " + "\n            ".join([*spec, send, *checks]) + ";")
        out.append("\n".join([*lines, "    }"]))
    return "\n\n".join(x.rstrip("\n") for x in out) + "\n}\n"


def _draft4(schema: Any) -> Any:
    """REST Assured's validator reads draft 4, where an exclusive limit is a flag and `const` is unknown."""
    if isinstance(schema, list):
        return [_draft4(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out = {k: _draft4(v) for k, v in schema.items() if k not in {"example", "default"} or isinstance(v, dict)}
    for limit, exclusive in (("minimum", "exclusiveMinimum"), ("maximum", "exclusiveMaximum")):
        if isinstance(out.get(exclusive), int | float) and not isinstance(out[exclusive], bool):
            out[limit], out[exclusive] = out[exclusive], True
    if "const" in out and not isinstance(schema.get("properties"), dict):
        out["enum"] = [out.pop("const")]
    if out.get("required") == []:
        del out["required"]
    return out


# --- Postman ----------------------------------------------------------------------------------------------


def postman_file(cases: list[TestCase]) -> str:
    items, variables = [], {"api_url"}
    for case, s in api_tests(cases):
        if s.repeat > 1:
            continue  # Postman repeats a whole collection, not one request
        variables |= set(re.findall(r"\{\{\s*([\w-]+)\s*\}\}", json.dumps(s.model_dump(exclude={"expect"}))))
        path, _, inline = s.path.partition("?")
        query = [{"key": k, "value": v if isinstance(v, str) else json.dumps(v)} for k, v in s.query.items()]
        query += [
            dict(zip(("key", "value"), p.partition("=")[::2], strict=True)) for p in inline.split("&") if p
        ]
        request: dict[str, Any] = {
            "method": s.method,
            "header": [{"key": k, "value": v} for k, v in s.headers.items()],
            "url": {
                "raw": "{{api_url}}" + path,
                "host": ["{{api_url}}"],
                "path": path.strip("/").split("/"),
                "query": query,
            },
        }
        if s.body is not None:
            raw = s.body if isinstance(s.body, str) else json.dumps(s.body, indent=2, ensure_ascii=False)
            request["body"] = {"mode": "raw", "raw": raw, "options": {"raw": {"language": "json"}}}
            request["header"].append({"key": "Content-Type", "value": "application/json"})
        checks = [
            f"pm.expect(pm.response.code).to.be.oneOf({s.expect.status});"
            if s.expect.status
            else "pm.expect(pm.response.code).to.be.below(500);"
        ]
        if s.expect.max_ms:
            checks.append(f"pm.expect(pm.response.responseTime).to.be.at.most({s.expect.max_ms});")
        if s.expect.body_schema:
            checks.append(f"pm.response.to.have.jsonSchema({json.dumps(s.expect.body_schema)});")
        title = json.dumps(f"TC-{case.number}: {case.title}")
        code = [f"pm.test({title}, function () {{", *(f"  {c}" for c in checks), "});"]
        items.append(
            {
                "name": f"TC-{case.number}: {case.title}",
                "request": request,
                "event": [{"listen": "test", "script": {"type": "text/javascript", "exec": code}}],
            }
        )
    schema = "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"
    return json.dumps(
        {
            "info": {"name": "QAMind API tests", "schema": schema},
            "protocolProfileBehavior": {"followRedirects": False},
            "item": items,
            "variable": [{"key": v, "value": ""} for v in sorted(variables)],
        },
        indent=2,
        ensure_ascii=False,
    )


# --- Karate -----------------------------------------------------------------------------------------------


def _js(text: str) -> str:
    """A JavaScript expression, with `{{name}}` read from the environment."""
    parts = re.split(r"\{\{\s*([\w-]+)\s*\}\}", text)
    out = [
        f"java.lang.System.getenv('QA_{p.upper().replace('-', '_')}')" if n % 2 else json.dumps(p)
        for n, p in enumerate(parts)
        if n % 2 or p
    ]
    return " + ".join(out) or "''"


def karate_file(cases: list[TestCase]) -> str:
    out = [
        "# API tests written by QAMind. Set API_URL, and a variable such as QA_TOKEN for each {{token}}.",
        "# Karate checks the status, the time and the required fields. The other formats check the whole schema.",
        "Feature: QAMind API tests",
        "",
        "Background:",
        "  * url java.lang.System.getenv('API_URL')",
        "  * configure followRedirects = false",
    ]
    for case, s in api_tests(cases):
        if s.repeat > 1:
            continue
        path, _, inline = s.path.partition("?")
        out += ["", f"Scenario: TC-{case.number}: {_comment(case.title)}"]
        # A plain string after `path` is encoded piece by piece, which would spoil the slashes.
        out.append(f"  * url java.lang.System.getenv('API_URL') + {_js(path)}")
        pairs = [p.partition("=")[::2] for p in inline.split("&") if p]
        pairs += [(k, v if isinstance(v, str) else json.dumps(v)) for k, v in s.query.items()]
        out += [f"  * param {_comment(k)} = {_js(v)}" for k, v in pairs]
        out += [f"  * header {_comment(k)} = {_js(v)}" for k, v in s.headers.items()]
        if s.body is not None:
            out.append("  * header Content-Type = 'application/json'")
            out.append(
                f"  * request {_js(s.body if isinstance(s.body, str) else json.dumps(s.body, ensure_ascii=False))}"
            )
        elif s.method in {"POST", "PUT", "PATCH"}:
            out.append("  * request ''")
        out.append(f"  * method {s.method.lower()}")
        wanted = f"{s.expect.status}.includes(responseStatus)" if s.expect.status else "responseStatus < 500"
        out.append(f"  * assert {wanted}")
        if s.expect.max_ms:
            out.append(f"  * assert responseTime <= {s.expect.max_ms}")
        schema = s.expect.body_schema or {}
        if schema.get("type") == "object" and schema.get("required"):
            fields = json.dumps(dict.fromkeys(schema["required"], "#present"), ensure_ascii=False)
            out.append(f"  * match response contains {fields}")
        elif schema.get("type") == "array":
            out.append("  * match response == '#array'")
    return "\n".join(out) + "\n"


# --- Playwright -------------------------------------------------------------------------------------------

_PLAYWRIGHT_HEAD = '''"""Browser tests written by QAMind.

Install: pip install pytest-playwright && playwright install chromium
Run:     APP_URL=https://test.example.com pytest test_browser.py

A value such as {{username}} is read from the environment variable QA_USERNAME.
"""

import os
import re

from playwright.sync_api import Page, expect

APP_URL = os.environ["APP_URL"].rstrip("/")


def fill(value):
    return re.sub(r"\\{\\{\\s*([\\w-]+)\\s*\\}\\}", lambda m: os.environ["QA_" + m[1].upper().replace("-", "_")], value)
'''


def playwright_file(cases: list[TestCase]) -> str:
    out = [_PLAYWRIGHT_HEAD]
    for case, script in browser_tests(cases):
        lines = [f"def {_function(case)}(page: Page):", f'    """{_comment(case.title)}"""']
        lines += [f"    {_playwright_line(step)}" for step in script.steps]
        out.append("\n".join(lines))
    return "\n\n\n".join(x.strip("\n") for x in out) + "\n"


def _text(value: str) -> str:
    return f"fill({value!r})" if "{{" in value else repr(value)


def _locator(step: Step) -> str:
    name = _text(step.name)
    match step.kind:
        case "field":
            return f"page.get_by_label({name}).or_(page.get_by_placeholder({name})).first"
        case "text":
            return f"page.get_by_text({name}).first"
        case "testid":
            return f"page.get_by_test_id({name}).first"
        case "css":
            return f"page.locator({name}).first"
    return f"page.get_by_role({step.kind!r}, name={name}).first"


def _playwright_line(step: Step) -> str:
    match step.action:
        case "open":
            return f"page.goto(APP_URL + {_text(step.name)})"
        case "size":
            width, height = step.name.split("x")
            return f'page.set_viewport_size({{"width": {width}, "height": {height}}})'
        case "press":
            return f"page.keyboard.press({_text(step.name)})"
        case "address":
            return f"expect(page).to_have_url(re.compile(re.escape({_text(step.name)})))"
        case "see":
            return f"expect({_locator(step)}).to_be_visible()"
        case "not_see":
            return f"expect({_locator(step)}).not_to_be_visible()"
        case "fill":
            return f"{_locator(step)}.fill({_text(step.value)})"
        case "choose":
            return f"{_locator(step)}.select_option(label={_text(step.value)})"
    return f"{_locator(step)}.{step.action}()"


# --- Spreadsheet ------------------------------------------------------------------------------------------


COLUMNS = [
    "Priority",
    "Test Scenario",
    "Descriptions",
    "Preconditions",
    "Test Steps",
    "Expected Result",
    "Actual Result",
]


def csv_file(cases: list[TestCase]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(COLUMNS)

    def safe(value: str) -> str:
        # A spreadsheet would run a cell that starts like this as a formula.
        return f"'{value}" if value[:1] in "=+-@\t\r" and value else value

    for c in cases:
        row = [
            c.priority.capitalize(),
            c.title,
            c.description,
            "\n".join(c.preconditions),
            _steps(c),
            c.expected,
            c.actual,
        ]
        writer.writerow(map(safe, row))
    return "\ufeff" + out.getvalue()  # the mark makes Excel read it as UTF-8


def _steps(case: TestCase) -> str:
    """The steps with the values to use. A browser test that nobody described in words shows its own steps."""
    steps = case.steps or (case.script or {}).get("lines") or []
    lines = [f"{n}. {s}" for n, s in enumerate(steps, 1)]
    if case.test_data:
        lines += ["Test data:", *(f"{d['name']}: {d['value']}" for d in case.test_data)]
    return "\n".join(lines)


FORMATS: dict[str, tuple[str, str, Callable[[list[TestCase]], str]]] = {
    "csv": ("test-cases.csv", "text/csv", csv_file),
    "playwright": ("test_browser.py", "text/x-python", playwright_file),
    "pytest": ("test_api.py", "text/x-python", pytest_file),
    "rest-assured": ("ApiTest.java", "text/x-java", rest_assured_file),
    "postman": ("qamind.postman_collection.json", "application/json", postman_file),
    "karate": ("qamind.feature", "text/plain", karate_file),
}
