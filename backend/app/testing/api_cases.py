"""API tests that follow from the description alone. Fixed rules, so the same file always gives the same tests."""

import copy
import re
from typing import Any

from app.testing.cases import CaseDraft, Category
from app.testing.openapi import Operation, Parameter
from app.testing.script import ApiScript, Expect

_INJECTION = "' OR '1'='1' --"
_REJECTED = [400, 422]
_NOBODY = [401, 403]
_SLOW_MS = 2000
_FORMATS = {
    "date": "2030-01-15",
    "date-time": "2030-01-15T10:00:00Z",
    "email": "test@example.com",
    "uuid": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
    "uri": "https://example.com",
    "url": "https://example.com",
    "ipv4": "192.0.2.1",
    "byte": "dGVzdA==",
}


def example(schema: dict[str, Any], depth: int = 0) -> Any:
    """A value that satisfies the schema, as far as that can be known."""
    for key in ("example", "const", "default"):
        if key in schema:
            return copy.deepcopy(schema[key])
    if schema.get("enum"):
        return schema["enum"][0]
    for key in ("oneOf", "anyOf"):
        if schema.get(key):
            return example(next((s for s in schema[key] if s.get("type") != "null"), schema[key][0]), depth)
    kind = _type(schema)
    if kind == "object":
        required = schema.get("required", [])
        return {
            name: example(part, depth + 1)
            for name, part in schema.get("properties", {}).items()
            if not part.get("readOnly") and (name in required or depth == 0)
        }
    if kind == "array":
        return [example(schema.get("items", {}), depth + 1)] * max(1, schema.get("minItems", 1))
    if kind in {"integer", "number"}:
        low, high = _limits(schema)
        value = low if low is not None else min(1, high) if high is not None else 1
        return value
    if kind == "boolean":
        return True
    text = _FORMATS.get(schema.get("format", ""), "test")
    text = text.ljust(schema.get("minLength", 0), "x")
    return text[: schema["maxLength"]] if "maxLength" in schema else text


def _type(schema: dict[str, Any]) -> str:
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), "string")
    return kind or ("object" if "properties" in schema else "array" if "items" in schema else "string")


def _limits(schema: dict[str, Any]) -> tuple[float | None, float | None]:
    """The lowest and highest valid value."""
    step = schema.get("multipleOf") or (1 if _type(schema) == "integer" else 0.01)
    low, high = schema.get("minimum"), schema.get("maximum")
    if schema.get("exclusiveMinimum") is not None:
        low = round(schema["exclusiveMinimum"] + step, 10)
    if schema.get("exclusiveMaximum") is not None:
        high = round(schema["exclusiveMaximum"] - step, 10)
    return low, high


def cases_for(op: Operation) -> list[CaseDraft]:
    base = _valid_request(op)
    reads = op.method in {"GET", "HEAD", "OPTIONS"}
    success = sorted(int(s) for s in op.responses if re.fullmatch(r"2\d\d", s))
    schema = next((op.responses[str(s)] for s in success if op.responses[str(s)]), None)
    cases = [
        _case(
            f"{op.name} answers as described",
            Category.functional,
            "high",
            base,
            Expect(status=success or [200, 201, 202, 204], body_schema=schema, max_ms=None),
            "The status and the content match the description.",
            changes_data=not reads,
        )
    ]
    if reads:
        cases.append(
            _case(
                f"{op.name} answers within {_SLOW_MS // 1000} seconds",
                Category.performance,
                "low",
                base,
                Expect(status=success or [200], max_ms=_SLOW_MS),
                f"The answer arrives within {_SLOW_MS} ms. Change the limit if you have agreed on another.",
            )
        )
    cases += _sign_in_cases(op, base, reads)
    cases += _input_cases(op, base)
    if "404" in op.responses and (missing := _unknown_id(op, base)):
        cases.append(
            _case(
                f"{op.name} says so when the item doesn't exist",
                Category.negative,
                "medium",
                missing,
                Expect(status=[404]),
                "The status is 404.",
            )
        )
    if "429" in op.responses:
        cases.append(
            _case(
                f"{op.name} limits the number of requests",
                Category.security,
                "medium",
                base.model_copy(update={"repeat": 60}),
                Expect(status=[429]),
                "At least one of 60 quick requests is refused with status 429.",
                changes_data=True,
            )
        )
    return [c.model_copy(update={"description": op.summary}) for c in cases]


def _case(title, category, priority, script, expect, expected, changes_data=False) -> CaseDraft:
    script = script.model_copy(update={"expect": expect}, deep=True)
    return CaseDraft(
        title=title[:300],
        category=category,
        priority=priority,
        steps=[
            f"Send {script.method} {script.path}" + (f" {script.repeat} times" if script.repeat > 1 else "")
        ],
        expected=expected,
        script=script,
        changes_data=changes_data,
    )


def _valid_request(op: Operation) -> ApiScript:
    if op.sample is not None:
        return ApiScript(
            method=op.method, path=op.path, **{**op.sample, "headers": op.sample["headers"] | op.auth}
        )
    path = op.path
    query, headers = {}, dict(op.auth)
    for p in op.parameters:
        if p.place == "path":
            path = path.replace(f"{{{p.name}}}", _path_value(p))
        elif p.required:
            (query if p.place == "query" else headers)[p.name] = (
                example(p.schema) if p.place == "query" else str(example(p.schema))
            )
    # A path parameter that nobody described still needs a value.
    path = re.sub(r"(?<!\{)\{([^{}]+)\}(?!\})", lambda m: "{{" + re.sub(r"\W", "_", m[1]) + "}}", path)
    return ApiScript(
        method=op.method,
        path=path,
        query=query,
        headers=headers,
        body=example(op.body) if op.body is not None else None,
    )


def _path_value(p: Parameter) -> str:
    """The id of something that exists can't be invented, so it becomes a variable for a person to set."""
    if "example" in p.schema or p.schema.get("enum"):
        return str(example(p.schema))
    return "{{" + re.sub(r"\W", "_", p.name) + "}}"


def _sign_in_cases(op: Operation, base: ApiScript, reads: bool) -> list[CaseDraft]:
    if not op.auth:
        return []
    without = {k: v for k, v in base.headers.items() if k not in op.auth}
    wrong = without | {k: re.sub(r"\{\{\w+\}\}", "not-valid", v) for k, v in op.auth.items()}
    return [
        _case(
            f"{op.name} refuses {who}",
            Category.security,
            "high",
            base.model_copy(update={"headers": headers}),
            Expect(status=_NOBODY),
            "The status is 401 or 403, and nothing is returned or changed.",
            changes_data=not reads,  # if the check is missing, the request goes through
        )
        for who, headers in (("requests without sign-in", without), ("wrong credentials", wrong))
    ]


def _input_cases(op: Operation, base: ApiScript) -> list[CaseDraft]:
    cases: list[CaseDraft] = []

    def refuse(what: str, category: Category, query: dict | None = None, body: Any = None) -> None:
        changed = {"query": query} if query is not None else {"body": body}
        cases.append(
            _case(
                f"{op.name} refuses {what}",
                category,
                "medium",
                base.model_copy(update=changed),
                Expect(status=_REJECTED),
                "The status is 400 or 422, and the answer says what is wrong.",
                changes_data=op.method != "GET",
            )
        )

    injected: ApiScript | None = None
    for p in op.parameters:
        if p.place != "query":
            continue
        if p.required:
            refuse(
                f"a missing {p.name}", Category.negative, {k: v for k, v in base.query.items() if k != p.name}
            )
        for what, value in _wrong(p.schema, in_address=True):
            refuse(f"{p.name} {what}", Category.boundary, base.query | {p.name: value})
        if injected is None and _type(p.schema) == "string" and not p.schema.get("enum"):
            injected = base.model_copy(update={"query": base.query | {p.name: _INJECTION}})

    if op.body and isinstance(base.body, dict):
        required = op.body.get("required", [])
        for name, part in op.body.get("properties", {}).items():
            if part.get("readOnly"):
                continue
            if name in required:
                rest = {k: v for k, v in base.body.items() if k != name}
                refuse(f"a missing {name}", Category.negative, body=rest)
            for what, value in _wrong(part):
                category = Category.negative if what == "of the wrong type" else Category.boundary
                refuse(f"{name} {what}", category, body=base.body | {name: value})
            if injected is None and _type(part) == "string" and not part.get("enum") and "format" not in part:
                injected = base.model_copy(update={"body": base.body | {name: _INJECTION}})
    if injected:
        cases.append(
            _case(
                f"{op.name} survives a database injection attempt",
                Category.security,
                "high",
                injected,
                Expect(),
                "The server doesn't fail: the status is below 500.",
                changes_data=op.method != "GET",
            )
        )
    return cases


def _wrong(schema: dict[str, Any], in_address: bool = False) -> list[tuple[str, Any]]:
    kind, found = _type(schema), []
    if kind in {"integer", "number"}:
        low, high = _limits(schema)
        step = 1 if kind == "integer" else 0.01
        if low is not None:
            found.append((f"below {low:g}", round(low - step, 10)))
        if high is not None:
            found.append((f"above {high:g}", round(high + step, 10)))
        found.append(("of the wrong type", "abc"))
    elif kind == "string":
        if schema.get("minLength"):
            found.append((f"shorter than {schema['minLength']} characters", "x" * (schema["minLength"] - 1)))
        if schema.get("maxLength") and schema["maxLength"] <= 5000:
            found.append((f"longer than {schema['maxLength']} characters", "x" * (schema["maxLength"] + 1)))
        if schema.get("enum"):
            found.append(("outside the list", "not-in-the-list"))
        elif schema.get("format") in {"date", "date-time", "email", "uuid"}:
            found.append((f"that is not a valid {schema['format']}", "not-valid"))
        elif not in_address:
            found.append(("of the wrong type", {"unexpected": True}))
    elif kind == "boolean":
        found.append(("of the wrong type", "maybe"))
    elif kind == "array" and not in_address:
        found.append(("of the wrong type", "not-a-list"))
    return found


def _unknown_id(op: Operation, base: ApiScript) -> ApiScript | None:
    ids = [p for p in op.parameters if p.place == "path"]
    if not ids:
        return None
    path = op.path
    for p in ids:
        kind = _type(p.schema)
        last = p is ids[-1]
        unknown = "999999999" if kind == "integer" else "00000000-0000-4000-8000-000000000000"
        path = path.replace(f"{{{p.name}}}", unknown if last else _path_value(p))
    return base.model_copy(update={"path": path})
