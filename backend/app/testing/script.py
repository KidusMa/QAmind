"""What an automated test does, as data.

Tests are written by a model from documents that anyone in a project can upload, so nothing here is ever run as
code. A browser test is a list of lines in a small language, and an API test is one request with expectations.
The runner carries them out, and `export.py` turns them into code for people who want to run it themselves.
"""

import json
import re
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, field_validator

KINDS = ("button", "link", "field", "heading", "tab", "text", "testid", "css")
_KIND = "|".join(KINDS)
_Q = r'"((?:[^"\\]|\\.)*)"'
_FORMS = [
    ("open", re.compile(rf"open {_Q}$"), ("name",)),
    ("size", re.compile(r'size "(\d{3,4}x\d{3,4})"$'), ("name",)),
    ("click", re.compile(rf"click ({_KIND}) {_Q}$"), ("kind", "name")),
    ("fill", re.compile(rf"fill ({_KIND}) {_Q} with {_Q}$"), ("kind", "name", "value")),
    ("choose", re.compile(rf"choose {_Q} in ({_KIND}) {_Q}$"), ("value", "kind", "name")),
    ("check", re.compile(rf"check ({_KIND}) {_Q}$"), ("kind", "name")),
    ("uncheck", re.compile(rf"uncheck ({_KIND}) {_Q}$"), ("kind", "name")),
    ("press", re.compile(rf"press {_Q}$"), ("name",)),
    ("see", re.compile(rf"see ({_KIND}) {_Q}$"), ("kind", "name")),
    ("not_see", re.compile(rf"not see ({_KIND}) {_Q}$"), ("kind", "name")),
    ("address", re.compile(rf"address contains {_Q}$"), ("name",)),
]
Action = Literal[
    "open", "size", "click", "fill", "choose", "check", "uncheck", "press", "see", "not_see", "address"
]
CHECKS = {"see", "not_see", "address"}
_VARIABLE = re.compile(r"\{\{\s*([A-Za-z_][\w-]*)\s*\}\}")


@dataclass
class Step:
    action: str
    name: str
    kind: str = ""
    value: str = ""

    def line(self) -> str:
        name, value = _quote(self.name), _quote(self.value)
        match self.action:
            case "open" | "size" | "press":
                return f"{self.action} {name}"
            case "address":
                return f"address contains {name}"
            case "fill":
                return f"fill {self.kind} {name} with {value}"
            case "choose":
                return f"choose {value} in {self.kind} {name}"
            case "not_see":
                return f"not see {self.kind} {name}"
        return f"{self.action} {self.kind} {name}"


def _quote(text: str) -> str:
    return '"' + " ".join(text.split()).replace("\\", "\\\\").replace('"', '\\"') + '"'


def parse_line(line: str) -> Step:
    line = line.strip()
    for action, pattern, fields in _FORMS:
        if match := pattern.match(line):
            values = {f: re.sub(r"\\(.)", r"\1", v) for f, v in zip(fields, match.groups(), strict=True)}
            if action == "open" and not re.match(r"/(?!/)", values["name"]):
                raise ValueError(f"“{line}”: give the path on the application, starting with one /.")
            return Step(action, **values)
    raise ValueError(f'“{line}” is not a step QAMind knows. For example: click button "Sign in"')


class BrowserScript(BaseModel):
    type: Literal["browser"] = "browser"
    lines: list[str] = Field(min_length=1, max_length=100)

    @field_validator("lines")
    @classmethod
    def _valid(cls, lines: list[str]) -> list[str]:
        steps = [parse_line(x) for x in lines if x.strip()]
        if not steps or steps[0].action not in {"open", "size"}:
            raise ValueError('Start with a page to open, such as: open "/"')
        if not any(s.action in CHECKS for s in steps):
            raise ValueError('Add at least one check, such as: see text "Welcome"')
        return [s.line() for s in steps]

    @property
    def steps(self) -> list[Step]:
        return [parse_line(x) for x in self.lines]


class Expect(BaseModel):
    # Accepted status codes. Empty means anything below 500.
    status: list[int] = []
    # The answer's JSON Schema, with every reference already filled in.
    body_schema: dict[str, Any] | None = None
    max_ms: int | None = Field(None, gt=0)


class ApiScript(BaseModel):
    type: Literal["api"] = "api"
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
    path: str = Field(max_length=2000)
    query: dict[str, Any] = {}
    headers: dict[str, str] = {}
    body: Any = None
    expect: Expect = Expect()
    # Above 1, the request is sent this often and one answer with an expected status is enough.
    repeat: int = Field(1, ge=1, le=100)

    @field_validator("path")
    @classmethod
    def _relative(cls, path: str) -> str:
        if not re.match(r"/(?!/)", path):
            raise ValueError("The path must start with one /.")
        return path

    @field_validator("headers")
    @classmethod
    def _headers(cls, headers: dict[str, str]) -> dict[str, str]:
        if any(re.search(r"[\r\n]", f"{k}{v}") for k, v in headers.items()):
            raise ValueError("Headers can't contain line breaks.")
        return headers


Script = Annotated[BrowserScript | ApiScript, Field(discriminator="type")]


def variables_in(script: BrowserScript | ApiScript) -> set[str]:
    return set(_VARIABLE.findall(json.dumps(script.model_dump(exclude={"expect"}))))


def variables_in_text(text: str) -> set[str]:
    return set(_VARIABLE.findall(text))


def fill_in(value: Any, variables: dict[str, str]) -> Any:
    """Replace `{{name}}` everywhere in a string, list or dict."""
    if isinstance(value, str):
        return _VARIABLE.sub(lambda m: variables.get(m[1], m[0]), value)
    if isinstance(value, list):
        return [fill_in(v, variables) for v in value]
    if isinstance(value, dict):
        return {k: fill_in(v, variables) for k, v in value.items()}
    return value
