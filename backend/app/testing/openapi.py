"""Read an API description: OpenAPI 3, Swagger 2 or a Postman collection."""

import json
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import yaml  # installed with langchain

from app.errors import PermanentError

METHODS = ("get", "post", "put", "patch", "delete", "head", "options")
_MAX_OPERATIONS = 200
_MAX_DEPTH = 8


@dataclass
class Parameter:
    name: str
    place: str  # path, query or header
    required: bool
    schema: dict[str, Any]


@dataclass
class Operation:
    method: str
    path: str
    summary: str = ""
    parameters: list[Parameter] = field(default_factory=list)
    body: dict[str, Any] | None = None  # schema of a JSON body
    body_required: bool = False
    responses: dict[str, dict[str, Any] | None] = field(default_factory=dict)  # status to schema
    auth: dict[str, str] = field(default_factory=dict)  # headers that sign the request in
    # From a Postman collection: the request as it was saved.
    sample: dict[str, Any] | None = None

    @property
    def name(self) -> str:
        return f"{self.method} {self.path}"


@dataclass
class ApiDescription:
    title: str
    operations: list[Operation]
    notes: list[str]


def read(text: str) -> ApiDescription:
    try:
        tree = json.loads(text) if text.lstrip().startswith("{") else yaml.load(text, yaml.CSafeLoader)
    except (ValueError, yaml.YAMLError, RecursionError) as exc:
        raise PermanentError("This file is not valid JSON or YAML.") from exc
    if not isinstance(tree, dict):
        raise PermanentError("This is not an OpenAPI, Swagger or Postman file.")
    try:
        if "item" in tree and "info" in tree:
            found = _postman(tree)
        elif isinstance(tree.get("paths"), dict):
            found = _openapi(tree)
        else:
            raise PermanentError("This is not an OpenAPI, Swagger or Postman file.")
    except (KeyError, TypeError, AttributeError, ValueError, RecursionError) as exc:
        raise PermanentError("This API description has mistakes that stop QAMind from reading it.") from exc
    if not found.operations:
        raise PermanentError("This file describes no requests.")
    if len(found.operations) > _MAX_OPERATIONS:
        found.notes.append(
            f"The file has {len(found.operations)} requests. Tests were written for the first {_MAX_OPERATIONS}."
        )
        found.operations = found.operations[:_MAX_OPERATIONS]
    return found


def _openapi(tree: dict[str, Any]) -> ApiDescription:
    old = "swagger" in tree
    schemes = (
        tree.get("securityDefinitions") if old else (tree.get("components") or {}).get("securitySchemes")
    ) or {}
    base = (tree.get("basePath") or "").rstrip("/") if old else ""
    if not old and (servers := tree.get("servers")):
        # Tests run against the address set in the project, so only a path such as /v1 matters here.
        base = urlsplit(re.sub(r"\{[^}]*\}", "x", str(servers[0].get("url", "")))).path.rstrip("/")
    operations, notes = [], []
    skipped = 0
    for path, item in tree["paths"].items():
        item = _resolve(tree, item)
        for method in METHODS:
            if method not in item:
                continue
            raw = item[method]
            merged = {}
            for p in [*(item.get("parameters") or []), *(raw.get("parameters") or [])]:
                p = _resolve(tree, p)
                merged[(p["name"], p["in"])] = p
            operation = Operation(
                method.upper(), base + path, raw.get("summary") or raw.get("operationId") or ""
            )
            unsupported = False
            for (name, place), p in merged.items():
                schema = _expand(tree, p.get("schema") or p)
                if "example" in p:
                    schema = {**schema, "example": p["example"]}
                if place == "body":
                    operation.body, operation.body_required = schema, bool(p.get("required"))
                elif place in {"path", "query", "header"}:
                    operation.parameters.append(Parameter(name, place, bool(p.get("required")), schema))
                elif place == "formData" and p.get("required"):
                    unsupported = True
            if body := raw.get("requestBody"):
                body = _resolve(tree, body)
                content = body.get("content") or {}
                kind = next((k for k in content if "json" in k), None)
                if kind:
                    operation.body = _expand(tree, content[kind].get("schema") or {})
                    if "example" in content[kind]:
                        operation.body = {**operation.body, "example": content[kind]["example"]}
                    operation.body_required = bool(body.get("required"))
                elif body.get("required"):
                    unsupported = True
            if unsupported:
                skipped += 1
                continue
            for status, reply in (raw.get("responses") or {}).items():
                reply = _resolve(tree, reply)
                if old:
                    schema = reply.get("schema")
                else:
                    content = reply.get("content") or {}
                    schema = next((c.get("schema") for k, c in content.items() if "json" in k), None)
                operation.responses[str(status)] = _expand(tree, schema) if schema else None
            security = raw.get("security", tree.get("security")) or []
            # An empty entry means that signing in is optional.
            if security and all(security):
                operation.auth = _auth(tree, schemes, security[0])
            operations.append(operation)
    if skipped:
        notes.append(f"{skipped} requests need a form or a file instead of JSON, and were left out.")
    return ApiDescription((tree.get("info") or {}).get("title") or "API", operations, notes)


def _auth(tree: dict[str, Any], schemes: dict[str, Any], wanted: dict[str, Any]) -> dict[str, str]:
    headers = {}
    for name in wanted:
        scheme = _resolve(tree, schemes.get(name) or {})
        kind = scheme.get("type")
        if kind == "apiKey" and scheme.get("in") == "header":
            headers[scheme["name"]] = "{{api_key}}"
        elif kind == "apiKey" and scheme.get("in") == "cookie":
            headers["Cookie"] = f"{scheme['name']}={{{{api_key}}}}"
        elif kind == "basic" or str(scheme.get("scheme")).lower() == "basic":
            headers["Authorization"] = "Basic {{basic_credentials}}"
        elif kind in {"http", "oauth2", "openIdConnect"}:
            headers["Authorization"] = "Bearer {{token}}"
    return headers


def _resolve(tree: dict[str, Any], node: Any) -> dict[str, Any]:
    for _ in range(20):
        if not (isinstance(node, dict) and isinstance(node.get("$ref"), str)):
            return node if isinstance(node, dict) else {}
        found: Any = tree
        if not node["$ref"].startswith("#/"):
            return {}  # another file, which we don't have
        for part in node["$ref"][2:].split("/"):
            found = found.get(part.replace("~1", "/").replace("~0", "~")) if isinstance(found, dict) else None
        node = found
    return {}


def _expand(tree: dict[str, Any], node: Any, depth: int = 0, seen: tuple[str, ...] = ()) -> dict[str, Any]:
    """A schema with references filled in. A schema that contains itself is cut off with “anything”."""
    if not isinstance(node, dict) or depth > _MAX_DEPTH:
        return {}
    if ref := node.get("$ref"):
        if ref in seen:
            return {}
        return _expand(tree, _resolve(tree, node), depth, (*seen, ref))
    keep = ("type", "format", "enum", "const", "example", "default", "minimum", "maximum", "exclusiveMinimum",
            "exclusiveMaximum", "minLength", "maxLength", "minItems", "maxItems", "pattern", "required", "readOnly",
            "writeOnly", "multipleOf")  # fmt: skip
    out: dict[str, Any] = {k: node[k] for k in keep if k in node}
    if "examples" in node and isinstance(node["examples"], list) and node["examples"]:
        out.setdefault("example", node["examples"][0])
    # OpenAPI 3.0 and Swagger write some things differently from JSON Schema.
    for limit, exclusive in (("minimum", "exclusiveMinimum"), ("maximum", "exclusiveMaximum")):
        if isinstance(out.get(exclusive), bool):
            if out.pop(exclusive) and limit in out:
                out[exclusive] = out.pop(limit)
    if not isinstance(out.get("required", []), list):
        out.pop("required")  # Swagger parameters use a boolean here
    if node.get("nullable") and isinstance(out.get("type"), str):
        out["type"] = [out["type"], "null"]
        if "enum" in out:
            out["enum"] = [*out["enum"], None]
    if isinstance(node.get("properties"), dict):
        out["properties"] = {k: _expand(tree, v, depth + 1, seen) for k, v in node["properties"].items()}
    if isinstance(node.get("items"), dict):
        out["items"] = _expand(tree, node["items"], depth + 1, seen)
    if "additionalProperties" in node:
        extra = node["additionalProperties"]
        out["additionalProperties"] = (
            extra if isinstance(extra, bool) else _expand(tree, extra, depth + 1, seen)
        )
    for key in ("anyOf", "oneOf"):
        if isinstance(node.get(key), list):
            out[key] = [_expand(tree, s, depth + 1, seen) for s in node[key]]
    for part in node.get("allOf") or []:  # merged, so that example values can be made for the whole
        part = _expand(tree, part, depth, seen)
        out["properties"] = {**part.pop("properties", {}), **out.get("properties", {})}
        out["required"] = sorted({*part.pop("required", []), *out.get("required", [])})
        out = {**part, **out}
    if node.get("allOf"):
        out.setdefault("type", "object")
    return out


def _postman(tree: dict[str, Any]) -> ApiDescription:
    operations: list[Operation] = []

    def walk(items: list[dict[str, Any]], auth: Any) -> None:
        for item in items:
            if "item" in item:
                walk(item["item"], item.get("auth") or auth)
            elif isinstance(item.get("request"), dict):
                operations.append(_postman_request(item, item["request"].get("auth") or auth))

    walk(tree["item"], tree.get("auth"))
    return ApiDescription(tree["info"].get("name") or "API", operations, [])


def _postman_request(item: dict[str, Any], auth: Any) -> Operation:
    request = item["request"]
    url = request.get("url") or ""
    if isinstance(url, dict):
        url = url.get("raw") or ""
    # The host is a variable such as {{baseUrl}} or a real address. Either way it is replaced.
    bare = re.sub(r"^(?:\{\{[^}]+\}\}|https?://[^/?#]+)", "", url)
    path, _, query = bare.partition("?")
    path = re.sub(r":([A-Za-z_]\w*)", r"{{\1}}", path) or "/"
    headers = {h["key"]: h.get("value") or "" for h in request.get("header") or [] if not h.get("disabled")}
    signed_in: dict[str, str] = {}
    kind = (auth or {}).get("type")
    if kind in {"bearer", "oauth2"}:
        signed_in["Authorization"] = "Bearer {{token}}"
    elif kind == "basic":
        signed_in["Authorization"] = "Basic {{basic_credentials}}"
    elif kind == "apikey":
        name = next((a["value"] for a in auth.get("apikey") or [] if a.get("key") == "key"), "X-API-Key")
        signed_in[name] = "{{api_key}}"
    for name in [h for h in headers if h.lower() == "authorization"]:
        # A real secret may be saved in the collection. It doesn't belong in a test.
        scheme = headers.pop(name).split(" ")[0]
        signed_in = {"Authorization": f"{scheme} {{{{token}}}}" if scheme else "{{token}}"}
    body = None
    if (request.get("body") or {}).get("mode") == "raw":
        raw = request["body"].get("raw") or ""
        try:
            body = json.loads(raw)
        except ValueError:
            body = raw or None
    replies = {str(r["code"]): None for r in item.get("response") or [] if isinstance(r.get("code"), int)}
    return Operation(
        method=str(request.get("method") or "GET").upper(),
        path=path if path.startswith("/") else f"/{path}",
        summary=item.get("name") or "",
        responses=replies,
        auth=signed_in,
        sample={
            "query": dict(p.partition("=")[::2] for p in query.split("&") if p),
            "headers": {k: v for k, v in headers.items() if k.lower() not in {"content-length", "host"}},
            "body": body,
        },
    )
