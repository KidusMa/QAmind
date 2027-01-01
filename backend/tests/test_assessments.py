"""Performance tests, security scans and the sign-off of a release."""

import base64
import io
import json
import threading
import time
import uuid
import zipfile
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import uvicorn
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse
from sqlalchemy import update

from app.agents.findings import Finding, in_order
from app.agents.performance import rules as speed
from app.agents.performance.schema import Limits, Measured, StageResult, Stats
from app.agents.security import code, packages, secrets, source
from app.agents.security.probe import Probe
from app.agents.security.source import SourceFile
from app.agents.sign_off import rules as verdicts
from app.agents.sign_off.schema import AREAS, Evidence, Gates
from app.config import get_settings
from app.db import new_session
from app.errors import PermanentError
from app.models import Assessment, TestRun, now
from app.testing import execute, openapi
from tests.test_model import model  # noqa: F401  (a fixture)
from tests.test_release import LIMIT, bank, plan
from tests.test_testing import demo, with_demo  # noqa: F401  (a fixture)

LIMITS = Limits(p95_ms=500, error_rate=1)


def start(who, project, run_jobs, kind, **options):
    reply = who.post(f"{project}/{kind}", **options)
    assert reply.status_code == 202, reply.text
    run_jobs()
    return who.get(f"{project}/assessments/{reply.json()['id']}").json()


def allow(who, project, **body):
    reply = who.put(f"{project}/testing-permission", json={"confirmed": True} | body)
    assert reply.status_code == 200, reply.text
    return reply.json()


def archive(**files) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, text in files.items():
            z.writestr("shop-abc123/" + name.replace("__", "/").replace("_DOT_", "."), text)
    return buffer.getvalue()


# --- Performance ------------------------------------------------------------------------------------------


def stage(name, users, p95, errors=0.0, rps=10.0, seconds=20.0, **requests):
    def stats(value):
        return Stats(count=200, errors=round(2 * errors), error_rate=errors, p50=value / 2, p95=value, p99=value,
                     max=value, kb=2)  # fmt: skip

    return StageResult(
        name=name, users=users, seconds=seconds, rps=rps, stats=stats(p95), statuses={"200": 200},
        requests={k: stats(v) for k, v in (requests or {"GET /a": p95}).items()},
    )  # fmt: skip


def measured(*stages, resources=(), windows=()):
    return Measured(stages=list(stages), windows=list(windows), resources=list(resources))


def test_courses_of_a_load():
    for kind in ("load", "scalability", "stress", "endurance"):
        for users, seconds, most in ((1, 10, 1), (3, 10, 12), (20, 60, 80), (500, 1800, 500)):
            stages = speed.stages_for(kind, users, seconds, most)
            assert stages[0].users == 1 and stages[0].name == "start"
            assert max(s.users for s in stages) <= max(users, most), "never more than allowed"
            assert abs(sum(s.seconds for s in stages) - seconds) < 2, (kind, users, seconds)
            assert all(s.seconds > 0 for s in stages)


def test_performance_rules():
    good = speed.report("load", measured(stage("start", 1, 50), stage("hold", 20, 90, rps=80)), LIMITS, 20)
    assert good.verdict == "passed" and good.capacity["users"] == 20

    slow = stage("hold", 20, 900, rps=22, **{"GET /fast": 80, "GET /slow": 2000})
    bad = speed.report("load", measured(stage("start", 1, 50), slow), LIMITS, 20)
    assert bad.verdict == "failed"
    assert any("/slow" in f.subject for f in bad.findings) and not any(
        "/fast" in f.subject for f in bad.findings
    )
    assert all(f.recommendation for f in bad.findings), "every finding says what to do"

    broken = stage("hold", 20, 90, errors=30)
    assert speed.report("load", measured(stage("start", 1, 50), broken), LIMITS, 20).verdict == "failed"

    steps = [stage("start", 1, 50, rps=2), stage("step", 5, 90, rps=10), stage("step", 10, 200, rps=20),
             stage("step", 20, 900, rps=21), stage("step", 40, 3000, rps=20), stage("recovery", 1, 50, rps=2)]  # fmt: skip
    stress = speed.report("stress", measured(*steps), LIMITS, 10)
    assert stress.capacity["users"] == 10, "the last level that was within the limits"
    assert any(f.category == "capacity" for f in stress.findings)
    ours = [s.model_copy(update={"own_cpu": 0.95}) for s in steps]
    blamed = speed.report("stress", measured(*ours), LIMITS, 10)
    assert not any(f.category == "capacity" for f in blamed.findings), (
        "our own limit is not the application's"
    )
    assert any("own load generator" in n for n in blamed.notes)


@pytest.fixture(scope="module")
def shop():
    """An application with every mistake that the probe looks for."""
    app = FastAPI(openapi_url=None)
    good = {"one": "ana", "two": "ben"}

    def signature(token):
        return token.rpartition(".")[2]

    @app.get("/", response_class=HTMLResponse)
    def home():
        reply = HTMLResponse("<!doctype html><html><p>Shop</p></html>", headers={"Server": "shop/1.2.3"})
        reply.set_cookie("session", "x")
        return reply

    @app.get("/.env")
    def settings():
        return PlainTextResponse("DB_PASSWORD=hunter2\n")

    @app.get("/api/search")
    def search(q: str = "", authorization: str = Header("")):
        if "'" in q:
            return PlainTextResponse(f'psycopg.errors.SyntaxError: syntax error at or near "{q}"', 500)
        return []

    @app.get("/api/hello", response_class=HTMLResponse)
    def hello(name: str = "you"):
        return f"<html><p>Hello {name}</p></html>"

    @app.get("/api/crash")
    def crash(n: str = "1"):
        if not n.isdigit():
            return PlainTextResponse('Traceback (most recent call last):\n  File "x.py", line 1', 500)
        return {}

    @app.get("/api/orders/{order}")
    def order(order: int, authorization: str = Header("")):
        if not authorization:
            raise HTTPException(401)
        return {"id": order, "owner": "ana"}  # accepts every token, and never asks whose order it is

    @app.get("/api/me")
    def me(authorization: str = Header("")):
        if signature(authorization) not in good:
            raise HTTPException(401)
        return {"name": good[signature(authorization)]}

    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="error", server_header=False))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    yield f"http://localhost:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    thread.join(5)


def described(auth=True, **paths):
    tree = {
        "openapi": "3.0.0",
        "info": {"title": "Shop", "version": "1"},
        "components": {"securitySchemes": {"b": {"type": "http", "scheme": "bearer"}}},
        "paths": {},
    }
    for path, parameters in paths.items():
        tree["paths"][path] = {
            "get": {
                "responses": {"200": {"description": "ok"}},
                "parameters": [
                    {"name": n, "in": place, "required": place == "path", "schema": {"type": t}, "example": e}
                    for n, place, t, e in parameters
                ],
            }
            | ({"security": [{"b": []}]} if auth else {})
        }
    return openapi.read(json.dumps(tree)).operations


def test_probe_finds_what_is_wrong(shop):
    def part(value):
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")

    token = f"{part({'alg': 'HS256'})}.{part({'sub': 'ana'})}.one"
    other = f"{part({'alg': 'HS256'})}.{part({'sub': 'ben'})}.two"
    operations = described(**{"/orders/{order}": [("order", "path", "integer", 1)], "/me": []}) + described(
        False,
        **{
            "/search": [("q", "query", "string", "shoe")],
            "/hello": [("name", "query", "string", "Ana")],
            "/crash": [("n", "query", "string", "1")],
        },
    )
    target = execute.Target(shop, f"{shop}/api", {"token": token, "other_token": other, "order": "1"})
    probe = Probe(target, operations, include_changes=False)
    probe.run()
    found = {f.title: f for f in probe.findings}
    assert {
        "Security headers are missing",
        "The server tells its version",
        "Session cookie without protection",
        "Settings with passwords are public",
        "Input reaches the database as SQL",
        "Input is shown without escaping",
        "Errors show how the application is built",
        "A wrong token is accepted",
        "One account can open the data of another",
        "Tokens never end",
        "A token without a signature is accepted",
    } <= found.keys(), sorted(found)
    assert "/orders" in found["A wrong token is accepted"].place
    text = json.dumps([f.model_dump() for f in probe.findings])
    assert token not in text and "hunter2" not in text, "no secret may be stored"
    states = {c.title: c.state for c in probe.checks}
    assert states["Encryption of the connection"] == "not_checked", "a local address says nothing about it"
    assert states["Sign-in is required"] == "ok"
    assert probe.sent < 100


def test_probe_does_not_accuse_a_good_application():
    from app.main import app as api

    server = uvicorn.Server(
        uvicorn.Config(api, port=0, log_level="error", server_header=False, lifespan="off")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    url = f"http://localhost:{server.servers[0].sockets[0].getsockname()[1]}"
    operations = described(**{"/projects": [], "/auth/me": []})
    probe = Probe(execute.Target(url, f"{url}/api", {"token": "abc"}), operations, False)
    probe.run()
    server.should_exit = True
    assert not [f for f in probe.findings if f.severity in ("critical", "high")], probe.findings


# --- Code -------------------------------------------------------------------------------------------------

BAD = {
    "src__db_DOT_py": """import hashlib, sqlite3, requests, yaml, subprocess
def find(db, name):
    return db.execute(f"select * from users where name = '{name}'")
def load(text):
    return yaml.load(text)
def call(url):
    return requests.get(url, verify=False)
def run(cmd):
    subprocess.run(cmd, shell=True)
""",
    "src__settings_DOT_py": 'AWS = "AKIAIOSFODNN7ABCDEFG"\nPASSWORD = "kX9#mQ2$vL7pWz"\n',
    "requirements_DOT_txt": "requests==2.19.1\nflask\n",
    "web__package-lock_DOT_json": json.dumps(
        {"lockfileVersion": 3, "packages": {"": {}, "node_modules/lodash": {"version": "4.17.4"}}}
    ),
}
GOOD = {
    "src__db_DOT_py": """import os, requests, yaml, subprocess
def find(db, name):
    return db.execute("select * from users where name = %s", (name,))
def load(text):
    return yaml.safe_load(text)
def call(url):
    return requests.get(url, timeout=5)
def run(path):
    subprocess.run(["ls", path], check=True)
PASSWORD = os.environ["PASSWORD"]
""",
}


def test_code_rules():
    bad, _ = source.from_zip(archive(**BAD))
    assert {f.path for f in bad} >= {"src/db.py", "requirements.txt"}, "without the folder around everything"
    found, _ = code.find(bad)
    text = " | ".join(f"{f.title} {f.place}" for f in found)
    assert {f.category for f in found} >= {"A05", "A08"}, text
    assert any(f.place == "src/db.py:3" and f.weakness == "CWE-89" for f in found), text
    leaked = secrets.find(bad)
    assert {f.place for f in leaked} == {"src/settings.py:1", "src/settings.py:2"}
    assert "AKIAIOSFODNN7ABCDEFG" not in str(leaked) and "kX9#mQ2$vL7pWz" not in str(leaked)
    good, _ = source.from_zip(archive(**GOOD))
    assert not code.find(good)[0] and not secrets.find(good), "safe code is left alone"
    with pytest.raises(PermanentError):
        source.from_zip(b"PK\x03\x04 broken")


def test_package_lists():
    files = [
        SourceFile("requirements.txt", "Requests[security]==2.19.1  # why\nflask>=1\n-r other.txt\n"),
        SourceFile(
            "package-lock.json",
            json.dumps({"packages": {"": {}, "node_modules/@a/b": {"version": "1.2.3"}, "node_modules/x": {"link": True}}}),
        ),
        SourceFile("go.sum", "github.com/a/b v1.2.3 h1:x=\ngithub.com/a/b v1.2.3/go.mod h1:y=\n"),
    ]  # fmt: skip
    listed, loose, _ = packages.read(files)
    known = {(p.ecosystem, p.name.lower(), p.version) for p in listed}
    assert {("PyPI", "requests", "2.19.1"), ("npm", "@a/b", "1.2.3")} <= known, known
    assert not any(p.name == "x" for p in listed)
    assert any("requirements.txt" in f.place for f in loose), "flask has no exact version"


@pytest.fixture
def osv(monkeypatch):
    """Answers like osv.dev. The entries are shortened from the real ones."""
    asked = []
    entries = {
        "GHSA-x84v-xcm2-53pg": {
            "id": "GHSA-x84v-xcm2-53pg", "aliases": ["CVE-2018-18074", "PYSEC-2018-28"],
            "summary": "Insufficiently Protected Credentials in Requests",
            "affected": [{"package": {"ecosystem": "PyPI", "name": "requests"},
                          "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "2.20.0"}]}]}],
            "database_specific": {"severity": "HIGH", "cwe_ids": ["CWE-522"]},
        },
        "PYSEC-2018-28": {"id": "PYSEC-2018-28", "aliases": ["CVE-2018-18074", "GHSA-x84v-xcm2-53pg"], "details": "x"},
        "GHSA-jf85-cpcp-j695": {
            "id": "GHSA-jf85-cpcp-j695", "aliases": ["CVE-2019-10744"], "summary": "Prototype Pollution in lodash",
            "affected": [{"package": {"ecosystem": "npm", "name": "lodash"},
                          "ranges": [{"type": "SEMVER", "events": [{"introduced": "0"}, {"fixed": "4.17.12"}]}]}],
            "database_specific": {"severity": "CRITICAL", "cwe_ids": ["CWE-1321"]},
        },
    }  # fmt: skip
    vulnerable = {
        ("requests", "2.19.1"): ["PYSEC-2018-28", "GHSA-x84v-xcm2-53pg"],
        ("lodash", "4.17.4"): ["GHSA-jf85-cpcp-j695"],
    }

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, body):
            data = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            queries = json.loads(self.rfile.read(int(self.headers["content-length"])))["queries"]
            asked.extend(queries)
            found = [vulnerable.get((q["package"]["name"], q["version"])) for q in queries]
            self._reply({"results": [{"vulns": [{"id": i} for i in f]} if f else {} for f in found]})

        def do_GET(self):
            self._reply(entries[self.path.rpartition("/")[2]])

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(get_settings(), "osv_url", f"http://127.0.0.1:{server.server_port}")
    yield asked
    server.shutdown()


def test_scan_of_code(person, run_jobs, osv):
    ana = person("Ana")
    project = ana.project()
    zipped = {"file": ("shop.zip", archive(**BAD))}
    quiet = start(ana, project, run_jobs, "security-scans", files=zipped)
    assert quiet["status"] == "ready", quiet["error"]
    assert osv == [], "nothing leaves the computer unless someone asked for it"
    assert quiet["result"]["parts"] == ["secrets", "code"]

    done = start(ana, project, run_jobs, "security-scans", files=zipped, data={"lookup_packages": "true"})
    result = done["result"]
    assert [s["name"] for s in done["steps"]] == [
        "read_code", "find_secrets", "check_packages", "review_code", "probe", "assemble",
    ]  # fmt: skip
    assert set(result["parts"]) == {"secrets", "packages", "code"}
    assert all(set(q) == {"package", "version"} for q in osv), "only names and versions"
    advisories = {f["title"]: f for f in result["findings"] if f["source"] == "advisory"}
    requests = advisories["requests 2.19.1 has a known vulnerability"]
    assert (requests["severity"], requests["weakness"]) == ("high", "CWE-522")
    assert "2.20.0" in requests["recommendation"] and "CVE-2018-18074" in requests["detail"]
    assert advisories["lodash 4.17.4 has a known vulnerability"]["severity"] == "critical"
    assert [c["code"] for c in result["owasp"]] == [f"A{n:02}" for n in range(1, 11)]
    states = {c["code"]: c["state"] for c in result["owasp"]}
    assert states["A03"] == states["A05"] == states["A07"] == "problem" and states["A06"] == "not_checked"
    order = ["critical", "high", "medium", "low", "info"]
    ranks = [order.index(f["severity"]) for f in result["findings"]]
    assert ranks == sorted(ranks)

    from app import storage

    with new_session() as db:
        folder = db.get_one(Assessment, uuid.UUID(done["id"])).folder
    with pytest.raises(storage.NotFound):
        storage.get(folder + "code.zip")

    # A finding becomes one bug, however often someone asks.
    finding = result["findings"][0]
    path = f"{project}/assessments/{done['id']}"
    first = ana.post(f"{path}/findings/{finding['key']}/bug").json()
    again = ana.post(f"{path}/findings/{finding['key']}/bug").json()
    assert first["id"] == again["id"] and first["status"] == "draft"
    assert len(ana.get(f"{project}/bugs").json()) == 1
    page = ana.get(f"{path}/report.html")
    assert page.status_code == 200 and "OWASP Top 10" in page.text and "kX9#mQ2$vL7pWz" not in page.text


def test_osv_out_of_reach_is_not_a_pass(person, run_jobs, monkeypatch):
    monkeypatch.setattr(get_settings(), "osv_url", "http://127.0.0.1:9")
    ana = person("Ana")
    project = ana.project()
    done = start(ana, project, run_jobs, "security-scans", files={"file": ("a.zip", archive(**BAD))},
                 data={"lookup_packages": "true"})  # fmt: skip
    assert done["status"] == "ready" and "packages" not in done["result"]["parts"]
    checks = [c for o in done["result"]["owasp"] for c in o["checks"]]
    assert next(c for c in checks if c["title"].startswith("No packages"))["state"] == "not_checked"


def test_a_model_reads_the_code(model, person, run_jobs):  # noqa: F811
    problem = {"detail": "Anyone can call it.", "severity": "high", "owasp": "A01", "cwe": "CWE-862",
               "file": "src/db.py", "recommendation": "Check the role."}  # fmt: skip
    answer = {"problems": [
        problem | {"title": "Search without a check", "quote": "def find(db, name):"},
        problem | {"title": "Invented", "quote": "def delete_everything():"},
    ]}  # fmt: skip
    model.replies = [(answer, "end_turn")]
    ana = person("Ana")
    done = start(ana, ana.project(), run_jobs, "security-scans", files={"file": ("a.zip", archive(**BAD))})
    assert done["status"] == "ready", done["error"]
    said = [f for f in done["result"]["findings"] if f["source"] == "model"]
    assert [(f["title"], f["place"]) for f in said] == [("Search without a check", "src/db.py:2")]
    sent = json.dumps(model.requests)
    assert "kX9#mQ2$vL7pWz" not in sent and "AKIAIOSFODNN7ABCDEFG" not in sent, "a model never sees secrets"


# --- Together ---------------------------------------------------------------------------------------------


def test_nothing_is_attacked_without_permission(person, run_jobs, demo):  # noqa: F811
    ana, project = with_demo(person, demo)
    load = {"kind": "load", "users": 2, "seconds": 10, "pages": ["/"]}
    refused = ana.post(f"{project}/performance-tests", json=load)
    assert refused.status_code == 409 and "owner" in refused.json()["detail"]
    assert ana.post(f"{project}/security-scans", data={"probe": "true"}).status_code == 409
    assert ana.post(f"{project}/security-scans").status_code == 409, "there must be something to scan"
    assert ana.put(f"{project}/testing-permission", json={"max_users": 5}).status_code == 422

    given = allow(ana, project, max_users=5)
    assert given["allowed"] and given["max_users"] == 5 and given["allowed_by"] == "Ana"
    too_many = ana.post(f"{project}/performance-tests", json=load | {"users": 6})
    assert too_many.status_code == 409 and "at most 5" in too_many.json()["detail"]
    ana.put(f"{project}/test-environment", json={"app_url": "https://www.example.com"})
    assert not ana.get(f"{project}/testing-permission").json()["allowed"], "it was for other addresses"
    assert ana.post(f"{project}/performance-tests", json=load).status_code == 409

    ben = person("Ben")
    for path in ("assessments?agent=security", "testing-permission", "quality-gates"):
        assert ben.get(f"{project}/{path}").status_code == 404
    ana.post(f"{project}/members", json={"email": ben.email, "role": "editor"})
    assert ben.get(f"{project}/quality-gates").status_code == 200
    assert ben.put(f"{project}/quality-gates", json={}).status_code == 403
    assert ben.put(f"{project}/testing-permission", json={"confirmed": True}).status_code == 403


def test_own_services_cannot_be_loaded(person, run_jobs):
    ana = person("Ana")
    project = ana.project()
    ana.put(f"{project}/test-environment", json={"app_url": "http://localhost:6333"})
    allow(ana, project)
    done = start(ana, project, run_jobs, "performance-tests", json={"pages": ["/"], "seconds": 10})
    assert done["status"] == "failed" and "own services" in done["error"]
    done = start(ana, project, run_jobs, "security-scans", data={"probe": "true"})
    assert done["status"] == "failed" and "own services" in done["error"]


def test_stopping(person, monkeypatch, demo, run_jobs):  # noqa: F811
    ana, project = with_demo(person, demo)
    allow(ana, project)
    body = {"users": 2, "seconds": 600, "pages": ["/"], "pause_ms": 200}
    test = ana.post(f"{project}/performance-tests", json=body).json()
    path = f"{project}/assessments/{test['id']}"
    for _ in range(100):
        found = ana.get(path).json()
        if any(s["name"] == "measure" and s["detail"] for s in found["steps"]):
            break
        time.sleep(0.1)
    assert ana.post(f"{project}/performance-tests", json=body).status_code == 409, "one at a time"
    assert ana.delete(path).status_code == 409
    began = time.monotonic()
    assert ana.post(f"{path}/cancel").status_code == 204
    run_jobs()
    assert time.monotonic() - began < 8, "not after the ten minutes that were planned"
    found = ana.get(path).json()
    assert found["status"] == "failed" and "stopped" in found["error"] and found["result"] is None
    assert not [s for s in found["steps"] if s["status"] == "running"]
    assert ana.get(f"{path}/report.html").status_code == 409
    assert ana.delete(path).status_code == 204


def test_release_from_evidence_to_decision(person, run_jobs, demo):  # noqa: F811
    ana, project = bank(person, demo, run_jobs)
    # Nobody looked at anything, so nothing may look good.
    empty = start(ana, project, run_jobs, "sign-offs", json={"title": "1.0"})["result"]
    states = {e["area"]: e["state"] for e in empty["evidence"]}
    assert set(states) == set(AREAS)
    assert empty["verdict"] == "no_go" and "passed" not in states.values(), states
    assert states["performance"] == states["security"] == states["functional"] == "missing"

    allow(ana, project)
    plan(ana, project, run_jobs, LIMIT)
    body = {"title": "1.1", "run_first": ["performance", "tests", "security"], "include_changes": True}
    ana.post(f"{project}/performance-tests", json={"users": 3, "seconds": 10, "pause_ms": 100})
    run_jobs()
    done = start(ana, project, run_jobs, "sign-offs", json=body)
    assert done["status"] == "ready", done
    steps = done["steps"]
    assert [s["name"] for s in steps] == ["run_tests", "run_security", "run_performance", "collect", "decide"]
    assert all(s["status"] == "ready" for s in steps)
    assert all(a["finished_at"] <= b["started_at"] for a, b in zip(steps[1:], steps[2:], strict=False))
    result = done["result"]
    evidence = {e["area"]: e for e in result["evidence"]}
    assert result["notes"] == []
    assert evidence["functional"]["state"] != "missing" and evidence["api"]["state"] == "failed"
    assert evidence["performance"]["state"] == "passed", evidence["performance"]
    assert evidence["security"]["state"] == "failed"
    assert any("Data without signing in" in p for p in evidence["security"]["problems"]), evidence["security"]
    assert evidence["accessibility"]["state"] == "missing"
    assert result["verdict"] == "no_go" and done["verdict"] == "no_go"
    assert ana.get(f"{project}/dashboard").json()["verdict"] == "not_ready"

    scan = ana.get(f"{project}/assessments?agent=security").json()[0]
    full = ana.get(f"{project}/assessments/{scan['id']}").json()["result"]
    assert set(full["parts"]) == {"secrets", "code", "probe"} and full["partial"]
    assert "demo-token" not in json.dumps(full)
    load = ana.get(f"{project}/assessments?agent=performance").json()[0]
    assert load["verdict"] == "passed" and load["capacity"]["users"] == 3

    # A judgement of a person counts, and is shown.
    for f in full["findings"]:
        ana.put(f"{project}/feedback", json={"agent": "security", "subject": f["subject"], "right": False})
    later = start(ana, project, run_jobs, "sign-offs", json={"title": "1.2"})
    after = {e["area"]: e for e in later["result"]["evidence"]}["security"]
    assert "no open findings" in after["detail"]
    assert after["state"] == "failed", "the tests about security still fail"
    assert later["result"]["accepted"]

    path = f"{project}/assessments/{done['id']}"
    against = ana.put(f"{path}/decision", json={"approved": True})
    assert against.status_code == 422 and "why" in against.json()["detail"]
    decided = ana.put(f"{path}/decision", json={"approved": True, "note": "Only for <b>the pilot</b>."})
    assert decided.json()["decision"]["by"] == "Ana"
    page = ana.get(f"{path}/report.html").text
    assert "NO-GO" in page and "Only for &lt;b&gt;the pilot&lt;/b&gt;." in page and "No evidence" in page
    actions = {e["action"] for e in ana.get(f"{project}/activity").json()}
    assert {"sign_off.approved", "sign_off.started", "active_testing.allowed"} <= actions


def test_stopping_a_sign_off_stops_the_others(person, demo, run_jobs, monkeypatch):  # noqa: F811
    from app.runner import run_tests

    ana, project = bank(person, demo, run_jobs)
    monkeypatch.setattr(run_tests, "send", lambda *_: None)
    started = ana.post(f"{project}/sign-offs", json={"title": "1", "run_first": ["tests"]}).json()
    time.sleep(0.5)
    path = f"{project}/assessments/{started['id']}"
    assert ana.get(path).json()["status"] == "running"
    assert ana.post(f"{project}/sign-offs", json={"title": "2"}).status_code == 409
    ana.post(f"{path}/cancel")
    assert ana.get(f"{project}/runs").json()[0]["status"] == "cancelled"
    run_jobs()
    assert ana.get(path).json()["status"] == "failed"


def test_old_evidence_is_not_enough(person, run_jobs, demo):  # noqa: F811
    ana, project = bank(person, demo, run_jobs)
    ids = [c["id"] for c in ana.get(f"{project}/tests").json() if c["category"] == "functional"]
    ana.post(f"{project}/runs", json={"ids": ids, "include_changes": True})
    run_jobs()

    def functional():
        result = start(ana, project, run_jobs, "sign-offs", json={"title": "x"})["result"]
        return {e["area"]: e for e in result["evidence"]}["functional"]

    fresh = functional()
    with new_session() as db:
        old = now() - timedelta(days=30)
        db.execute(
            update(TestRun).where(TestRun.project_id == uuid.UUID(project[10:])).values(created_at=old)
        )
        db.commit()
    aged = functional()
    assert "out of date" not in fresh["detail"] and "out of date" in aged["detail"]
    assert aged["state"] == "warning" or fresh["state"] == "failed"


# --- The verdict ------------------------------------------------------------------------------------------


def verdict(required=None, **states):
    evidence = [
        Evidence(area=a, title=AREAS[a], state=states.get(a, "passed"), detail="d", action="a",
                 blocks_when_missing=a != "regression")
        for a in AREAS
    ]  # fmt: skip
    gates = Gates(required=required) if required is not None else Gates()
    return verdicts.decide(evidence, gates, 100, "high", [], None)


def test_verdicts():
    assert verdict().verdict == "go"
    for state in ("failed", "missing"):
        blocked = verdict(security=state)
        assert blocked.verdict == "no_go" and [b.area for b in blocked.blockers] == ["security"]
        assert "ecurity" in blocked.summary
        assert verdict(accessibility=state).verdict == "conditions", "not required by default"
        assert verdict(required=["accessibility"], accessibility=state).verdict == "no_go"
    assert verdict(security="warning").verdict == "conditions"
    assert verdict(regression="missing").verdict == "conditions", "there may be no change to look at"
    assert verdict(regression="failed").verdict == "no_go"
    assert verdict(required=[], functional="failed").verdict == "conditions", "never go with an open problem"
    mixed = verdict(security="failed", performance="missing", manual="missing")
    assert len(mixed.blockers) == 2 and len(mixed.conditions) == 1 and mixed.known == len(AREAS) - 2


def test_findings_are_the_same_in_later_scans():
    one = Finding(title="A", detail="x", severity="low", category="A01", place="b.py:3")
    two = one.model_copy(update={"severity": "high", "detail": "y"})
    assert one.key == two.key
    assert [f.severity for f in in_order([one, two])] == ["high"]
