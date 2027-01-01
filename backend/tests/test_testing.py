"""Test cases, API tests and test runs. Browser tests need `--with-requirements requirements-runner.txt`."""

import csv
import io
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from app.agents.test_cases.schema import Written
from app.config import get_settings
from app.errors import PermanentError
from app.models import TestResult, TestRun, now
from app.security import read_variables
from app.testing import api_cases, execute, export, openapi, report
from app.testing.script import ApiScript, BrowserScript, Step, parse_line, variables_in
from tests.test_design import PICTURES, SAMPLE, add_sample
from tests.test_model import EXTRACTION, REVIEW, model  # noqa: F401  (a fixture)
from tests.test_text import SPEC

API_FILE = Path(__file__).parents[2] / "samples" / "transfers-api.yaml"
DEMO = {"token": "demo-token", "username": "ana@example.com", "password": "demo-password"}
SIGN_IN = [
    'open "/"',
    'fill field "Email" with "{{username}}"',
    'fill field "Password" with "{{password}}"',
    'click button "Sign in"',
]


def test_script_language():
    lines = [
        *SIGN_IN,
        'choose "Oak Street Dental" in field "Payee"',
        'not see text "He said \\"no\\""',
        'size "390x844"',
        'press "Tab"',
        'address contains "/home"',
        'check field "I agree"',
        'uncheck field "Newsletter"',
        'see heading "Send money"',
    ]
    script = BrowserScript(lines=[*lines, "  "])
    assert script.lines == lines and variables_in(script) == {"username", "password"}
    assert parse_line(lines[5]).name == 'He said "no"'
    odd = Step("see", 'a\\b "c"\nd', "text")
    assert parse_line(odd.line()).name == 'a\\b "c" d'
    for bad in (['see text "x"'], ['open "/"'], ['open "//evil.com"', 'see text "x"'], ['open "http://x"'],
                ['open "/"', "run rm -rf"], []):  # fmt: skip
        with pytest.raises(ValueError):
            BrowserScript(lines=bad)
    for path in ("//evil.com/x", "https://evil.com", ""):
        with pytest.raises(ValueError):
            ApiScript(method="GET", path=path)


def test_api_cases():
    api = openapi.read(API_FILE.read_text(encoding="utf-8"))
    cases = {c.title: c for o in api.operations for c in api_cases.cases_for(o)}
    good = cases["POST /api/transfers answers as described"]
    assert good.changes_data and good.script.body == {
        "payee_id": 1,
        "amount": 25,
        "reference": "Rent for March",
    }
    assert good.script.headers == {"Authorization": "Bearer {{token}}"} and good.script.expect.status == [201]
    schema = good.script.expect.body_schema
    assert schema["properties"]["reference"]["type"] == ["string", "null"], (
        "references and nullable are filled in"
    )
    assert cases["POST /api/transfers refuses amount above 5000"].script.body["amount"] == 5000.01
    assert "Authorization" not in cases["GET /api/payees refuses requests without sign-in"].script.headers
    assert not cases["GET /api/transfers refuses limit below 1"].changes_data


def test_api_descriptions():
    swagger = {
        "swagger": "2.0", "info": {"title": "Old"}, "basePath": "/v1",
        "securityDefinitions": {"k": {"type": "apiKey", "in": "header", "name": "X-Key"}},
        "definitions": {"Node": {"type": "object", "properties": {"child": {"$ref": "#/definitions/Node"}}}},
        "paths": {"/nodes/{node-id}": {"get": {"security": [{"k": []}], "parameters": [
            {"name": "node-id", "in": "path", "required": True, "type": "string"}],
            "responses": {"200": {"schema": {"$ref": "#/definitions/Node"}}, "404": {}, "429": {}}}}},
    }  # fmt: skip
    (op,) = openapi.read(json.dumps(swagger)).operations
    assert op.path == "/v1/nodes/{node-id}" and op.auth == {"X-Key": "{{api_key}}"}
    cases = api_cases.cases_for(op)
    assert cases[0].script.path == "/v1/nodes/{{node_id}}", "an existing id can't be invented"
    assert any(c.script.repeat > 1 and c.changes_data for c in cases)

    postman = {"info": {"name": "P"}, "auth": {"type": "bearer"}, "item": [{"name": "Folder", "item": [
        {"name": "Add", "request": {"method": "POST", "header": [{"key": "Authorization", "value": "Bearer real-secret"}],
         "url": {"raw": "{{baseUrl}}/users/:id?x=1"}, "body": {"mode": "raw", "raw": "{\"a\": 1}"}},
         "response": [{"code": 201}]}]}]}  # fmt: skip
    (op,) = openapi.read(json.dumps(postman)).operations
    cases = api_cases.cases_for(op)
    s = cases[0].script
    assert (s.path, s.query, s.body, s.expect.status) == ("/users/{{id}}", {"x": "1"}, {"a": 1}, [201])
    assert "real-secret" not in json.dumps([c.model_dump(mode="json") for c in cases])
    for bad in (
        "hello",
        "[]",
        "{",
        '{"openapi": "3.0.0", "paths": {}}',
        '{"openapi": "3.0.0", "paths": {"/a": 1}}',
    ):
        with pytest.raises(PermanentError):
            openapi.read(bad)


def test_the_worker_leaves_runs_to_the_runner():
    """It has no browser, and Dramatiq workers take every queue whose module they import."""
    code = "import app.tasks, sys; print('app.runner' in sys.modules)"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert done.stdout.split()[-1] == "False"


def test_own_services_are_off_limits():
    assert execute.is_off_limits("http://localhost:5432") and execute.is_off_limits("http://127.0.0.1:6333/x")
    assert execute.is_off_limits("http://169.254.169.254/latest/meta-data")
    assert not execute.is_off_limits("http://localhost:9000/api")


@pytest.fixture(scope="module")
def demo():
    from app.demo import app

    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    yield f"http://localhost:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    thread.join(5)


def with_demo(person, demo, **variables):
    ana = person("Ana")
    project = ana.project()
    assert (
        ana.put(f"{project}/test-environment", json={"app_url": demo, "api_url": f"{demo}/api"}).status_code
        == 204
    )
    for name, value in (DEMO | variables).items():
        assert (
            ana.put(f"{project}/test-environment/variables/{name}", json={"value": value}).status_code == 204
        )
    return ana, project


def upload_api(ana, project):
    reply = ana.post(
        f"{project}/documents",
        files={"file": ("transfers-api.yaml", API_FILE.read_bytes())},
        data={"kind": "api_spec"},
    )
    assert reply.status_code == 202, reply.text
    return reply.json()["id"]


def browser_test(title, *lines, **extra):
    return {"title": title, "category": "functional", "priority": "high",
            "script": {"type": "browser", "lines": list(lines)}} | extra  # fmt: skip


def finish(ana, project, run_jobs, ids, **options):
    started = ana.post(f"{project}/runs", json={"ids": ids} | options)
    assert started.status_code == 202, started.text
    run_jobs()
    path = f"{project}/runs/{started.json()['id']}"
    return path, ana.get(path).json(), ana.get(f"{path}/results").json()


def test_api_tests_from_file_to_results(person, run_jobs, demo):
    ana, project = with_demo(person, demo)
    document = upload_api(ana, project)
    run_jobs()
    assert ana.post(f"{project}/tests/generate", json={"document_id": document}).status_code == 202
    run_jobs()
    done = ana.get(f"{project}/tests/generations/latest").json()
    assert done["status"] == "ready" and done["agent"] == "api_tests", done
    assert [s["name"] for s in done["steps"]] == ["read_api", "gather_context", "assemble"]
    cases = ana.get(f"{project}/tests").json()
    assert done["result"]["created"] == len(cases) == 28
    assert ana.get(f"{project}/analyses").json() == []

    ana.post(f"{project}/tests/generate", json={"document_id": document})
    run_jobs()
    again = ana.get(f"{project}/tests/generations/latest").json()["result"]
    assert (again["created"], again["known"]) == (0, 28), "a second time adds nothing"

    ids = [c["id"] for c in cases]
    _, run, results = finish(ana, project, run_jobs, ids)
    assert len(results) == sum(not c["changes_data"] for c in cases), "tests that change data need a choice"
    path, run, results = finish(ana, project, run_jobs, ids, include_changes=True)
    assert run["status"] == "done", run
    wrong = {r["title"] for r in results if r["outcome"] != "passed"}
    assert wrong == {
        "POST /api/transfers refuses amount above 5000",
        "GET /api/transfers/{transfer_id} refuses requests without sign-in",
        "GET /api/transfers/{transfer_id} refuses wrong credentials",
    }, "exactly the mistakes that the demo has"
    failed = next(r for r in results if "above 5000" in r["title"])
    detail = ana.get(f"{path}/results/{failed['id']}")
    assert failed["message"] == "The status is 201, not 400 or 422."
    assert "demo-token" not in detail.text and "{{token}}" in detail.text, "secrets must not be stored"
    page = ana.get(f"{path}/report.html")
    assert page.headers["content-type"].startswith("text/html")
    assert f'filename="qamind-run-{run["number"]}.html"' in page.headers["content-disposition"]
    assert "3 failed" in page.text and "25 passed" in page.text and "89% passed" in page.text
    assert page.text.count('<details class="box test') == 28
    assert "The status is 201, not 400 or 422." in page.text and "demo-token" not in page.text
    assert person("Ben").get(f"{path}/report.html").status_code == 404


def test_missing_variables_and_dead_servers_block(person, run_jobs, demo):
    ana, project = with_demo(person, demo)
    script = {"type": "api", "method": "GET", "path": "/things/{{thing_id}}", "expect": {"status": [200]}}
    case = {"title": "T", "category": "functional", "priority": "low", "script": script}
    first = ana.post(f"{project}/tests", json=case).json()["id"]
    second = ana.post(f"{project}/tests", json=case | {"script": script | {"path": "/x"}}).json()["id"]
    ana.put(f"{project}/test-environment", json={"api_url": "http://localhost:1"})
    _, run, results = finish(ana, project, run_jobs, [first, second], retries=2)
    assert run["counts"] == {"blocked": 2}
    assert "thing_id" in results[0]["message"] and "could not be reached" in results[1]["message"]
    ana.put(f"{project}/test-environment", json={"api_url": "http://localhost:6333"})
    _, _, results = finish(ana, project, run_jobs, [second])
    assert "own services" in results[0]["message"]


def test_schema_check():
    script = ApiScript(method="GET", path="/", expect={"status": [200], "body_schema": {
        "type": "array", "items": {"type": "object", "required": ["id"], "properties": {"id": {"type": "integer"}}}}})  # fmt: skip
    assert execute.check_reply(script, 200, b'[{"id": 1}]', 5) == []
    (problem,) = execute.check_reply(script, 200, b'[{"id": 1}, {"id": "2"}]', 5)
    assert problem.startswith("In [1].id:")
    assert execute.check_reply(script, 200, b"<html>", 5) == ["The answer is not JSON."]


def test_browser_run(person, run_jobs, demo):
    ana, project = with_demo(person, demo)
    works = browser_test("Send money", *SIGN_IN, 'see heading "Send money"', 'choose "Oak Street Dental" in field "Payee"',
                         'fill field "Amount" with "25"', 'press "Enter"', 'see text "Transfer sent"', changes_data=True)  # fmt: skip
    fee = browser_test(
        "Shows the fee", *SIGN_IN, 'fill field "Amount" with "25"', 'click button "Send"', 'see text "Fee"'
    )
    manual = browser_test("By hand") | {"script": None}
    ids = [ana.post(f"{project}/tests", json=t).json()["id"] for t in (works, fee, manual)]
    path, run, results = finish(ana, project, run_jobs, ids, include_changes=True, retries=1)
    assert run["counts"] == {"passed": 1, "failed": 1}, [r["message"] for r in results]
    assert [r["attempts"] for r in results] == [1, 2]
    failed = ana.get(f"{path}/results/{results[1]['id']}").json()
    assert failed["message"] == "There is no text “Fee” on the page."
    assert [s["status"] for s in failed["detail"]["steps"]] == ["passed"] * 6 + ["failed"]
    assert any(n["url"].endswith("/login") and n["status"] == 200 for n in failed["detail"]["network"])
    assert set(failed["files"]) == {"screenshot.png", "video.webm"}
    assert ana.get(f"{path}/results/{failed['id']}/video.webm").content.startswith(b"\x1a\x45\xdf\xa3")
    assert ana.get(f"{path}/results/{failed['id']}/screenshot.png").content.startswith(b"\x89PNG")
    part = ana.get(f"{path}/results/{failed['id']}/video.webm", headers={"Range": "bytes=1-3"})
    page = ana.get(f"{path}/report.html").text
    assert page.count('src="data:image/png;base64,iVBOR') == 2 and "Videos are not part of this file." in page
    assert page.index("Shows the fee") < page.index("Send money"), "failures come first"
    assert part.status_code == 206 and part.content == b"\x45\xdf\xa3"
    assert ana.get(f"{path}/results/{failed['id']}/other.txt").status_code == 404
    assert ana.delete(path).status_code == 204
    assert ana.get(f"{path}/results/{failed['id']}/screenshot.png").status_code == 404


def test_a_page_cannot_reach_own_services(demo, tmp_path):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=get_settings().browser_path)
        page = browser.new_page()
        page.route("**/*", execute.guard)
        page.goto(demo)
        fetch = "u => fetch(u, {mode: 'no-cors'}).then(() => 'reached', () => 'stopped')"
        assert page.evaluate(fetch, "http://localhost:6333/") == "stopped"
        assert page.evaluate(fetch, demo) == "reached"
        browser.close()


def test_editing_and_access(person):
    owner, editor, viewer, stranger = (person(n) for n in ("Olga", "Ed", "Vi", "Sam"))
    project = owner.project()
    for who, role in ((editor, "editor"), (viewer, "viewer")):
        owner.post(f"{project}/members", json={"email": who.email, "role": role})
    case = browser_test("Opens", 'open "/"', 'see text "x"')
    made = editor.post(f"{project}/tests", json=case).json()
    assert made["number"] == 1 and editor.post(f"{project}/tests", json=case).json()["number"] == 2
    path = f"{project}/tests/{made['id']}"
    bad = editor.put(path, json=browser_test("Opens", 'open "/"', "dance"))
    assert bad.status_code == 422 and "not a step QAMind knows" in bad.text
    assert editor.put(path, json=case | {"title": "New"}).json()["title"] == "New"
    assert viewer.get(f"{project}/tests").status_code == 200
    assert viewer.post(f"{project}/tests", json=case).status_code == 403
    assert viewer.post(f"{project}/runs", json={"ids": [made["id"]]}).status_code == 403
    no_address = editor.post(f"{project}/runs", json={"ids": [made["id"]]})
    assert no_address.status_code == 409 and "Set the address" in no_address.json()["detail"]

    environment = f"{project}/test-environment"
    assert editor.put(environment, json={"app_url": "http://x.example"}).status_code == 403
    assert editor.put(f"{environment}/variables/token", json={"value": "secret"}).status_code == 403
    assert owner.put(environment, json={"app_url": "ftp://x"}).status_code == 422
    owner.put(f"{environment}/variables/token", json={"value": "hush-hush"})
    seen = viewer.get(environment)
    assert seen.json()["variables"] == ["token"] and "hush" not in seen.text
    assert owner.delete(f"{environment}/variables/token").status_code == 204
    assert viewer.get(environment).json()["variables"] == []

    for path in ("tests", "runs", "test-environment", "tests/export/csv"):
        assert stranger.get(f"{project}/{path}").status_code == 404
    other = stranger.project()
    assert stranger.post(f"{other}/tests/delete", json={"ids": [made["id"]]}).status_code == 204
    assert len(owner.get(f"{project}/tests").json()) == 2, "ids from another project are ignored"
    assert stranger.put(f"{other}/tests/{made['id']}", json=case).status_code == 404


def test_cancel(person, monkeypatch):
    from app.runner import run_tests

    ana = person("Ana")
    project = ana.project()
    ana.put(f"{project}/test-environment", json={"app_url": "http://x.example"})
    case = ana.post(f"{project}/tests", json=browser_test("T", 'open "/"', 'see text "x"')).json()["id"]
    monkeypatch.setattr(run_tests, "send", lambda *_: None)
    run = f"{project}/runs/{ana.post(f'{project}/runs', json={'ids': [case]}).json()['id']}"
    assert ana.delete(run).status_code == 409
    assert ana.post(f"{run}/cancel").status_code == 204
    assert ana.get(run).json()["counts"] == {"skipped": 1}
    assert ana.post(f"{run}/cancel").status_code == 409


def test_cases_without_a_model(person, run_jobs):
    ana = person("Ana")
    project = ana.project()
    document = ana.document(project, SPEC)
    design = add_sample(ana, project, SAMPLE / "send-money.json", *PICTURES).json()["id"]
    run_jobs()
    ana.post(f"{project}/tests/generate", json={"document_id": document.split("/")[-1]})
    run_jobs()
    cases = ana.get(f"{project}/tests").json()
    assert cases and all(c["engine"] == "rules" and c["script"] is None for c in cases)
    assert any(c["category"] == "boundary" and "5,000 EUR" in c["title"] for c in cases), [
        c["title"] for c in cases
    ]

    ana.post(f"{project}/tests/generate", json={"design_id": design})
    run_jobs()
    assert "Review this design first" in ana.get(f"{project}/tests/generations/latest").json()["error"]
    ana.post(f"{project}/designs/{design}/reviews")
    run_jobs()
    ana.post(f"{project}/tests/generate", json={"design_id": design})
    run_jobs()
    done = ana.get(f"{project}/tests/generations/latest").json()
    assert done["status"] == "ready" and done["result"]["created"] == 13
    assert len({c["number"] for c in ana.get(f"{project}/tests").json()}) == len(cases) + 13


def written(title, browser, refs=()):
    return {"title": title, "category": "functional", "priority": "high", "preconditions": [], "steps": ["Do it"],
            "description": f"About {title}",
            "test_data": [], "expected": "Done", "requirement_ids": list(refs), "browser": browser}  # fmt: skip


def test_cases_with_a_model(model, person, run_jobs):  # noqa: F811
    ana = person("Ana")
    project = ana.project()
    document = ana.document(project, SPEC)
    run_jobs()
    model.replies = [(EXTRACTION, "end_turn"), (REVIEW, "end_turn")]
    ana.post(f"{document}/analyses")
    run_jobs()
    Written.model_validate({"cases": [written("x", True)]})
    step = {"kind": "text", "value": ""}
    good = [step | {"action": "open", "name": "/"}, step | {"action": "see", "name": 'The "limit"'}]
    model.replies = [
        ({"cases": [written("One", True, ["REQ-1", "REQ-88"]), written("Two", True), written("Three", False)]}, "end_turn"),
        ({"cases": [written("Four", True)]}, "end_turn"),
        ({"cases": [written("one", False)]}, "end_turn"),
        ({"automations": [
            {"case": 1, "steps": good, "changes_data": True},
            {"case": 2, "steps": good[:1], "changes_data": False},
            {"case": 3, "steps": good, "changes_data": False},
            {"case": 4, "steps": [], "changes_data": False},
        ]}, "end_turn"),
    ]  # fmt: skip
    ana.post(f"{project}/tests/generate", json={"document_id": document.split("/")[-1]})
    run_jobs()
    done = ana.get(f"{project}/tests/generations/latest").json()
    assert done["status"] == "ready", done
    assert done["result"] == {
        "created": 4,
        "automated": 1,
        "known": 1,
        "notes": ["No test case refers to REQ-2."],
        "samples": 0,
    }
    cases = {c["title"]: c for c in ana.get(f"{project}/tests").json()}
    assert (
        cases["One"]["script"]["lines"] == ['open "/"', 'see text "The \\"limit\\""']
        and cases["One"]["changes_data"]
    )
    assert (cases["One"]["description"], cases["One"]["actual"]) == ("About One", "")
    assert cases["One"]["refs"] == ["REQ-1"], "made-up ids must be dropped"
    assert not any(cases[t]["script"] for t in ("Two", "Three", "Four")), (
        "a test that checks nothing stays manual"
    )
    assert "- Four" in model.requests[4]["body"]["messages"][0]["content"], (
        "later groups know the earlier cases"
    )


def test_api_tests_with_a_model(model, person, run_jobs, demo):  # noqa: F811
    ana, project = with_demo(person, demo)
    document = upload_api(ana, project)
    run_jobs()
    extra = {"title": "Unknown payee", "operation": 3, "category": "negative", "priority": "high", "reason": "r",
             "path": "/api/transfers", "query": "{}", "body": '{"payee_id": 99, "amount": 5}', "statuses": [422],
             "expected": "Refused"}  # fmt: skip
    broken = [extra | {"operation": 50}, extra | {"body": "{oops"}, extra | {"path": "http://evil"}]
    model.replies = [({"tests": [extra, *broken]}, "end_turn")]
    ana.post(f"{project}/tests/generate", json={"document_id": document})
    run_jobs()
    cases = {c["title"]: c for c in ana.get(f"{project}/tests").json()}
    assert len(cases) == 29 and cases["Unknown payee"]["script"]["headers"] == {
        "Authorization": "Bearer {{token}}"
    }
    _, run, _ = finish(ana, project, run_jobs, [cases["Unknown payee"]["id"]], include_changes=True)
    assert run["counts"] == {"passed": 1}


def test_exported_python_runs(person, run_jobs, demo, tmp_path):
    ana, project = with_demo(person, demo)
    document = upload_api(ana, project)
    run_jobs()
    ana.post(f"{project}/tests/generate", json={"document_id": document})
    run_jobs()
    tricky = 'Quote " and \\ and """ and */ {{token}}'
    ana.post(f"{project}/tests", json=browser_test(tricky, *SIGN_IN, 'see heading "Send money"'))
    ana.post(f"{project}/tests", json=browser_test("=1+1", 'open "/"', 'see text "nope"'))
    for form, (name, _, _) in export.FORMATS.items():
        reply = ana.get(f"{project}/tests/export/{form}")
        assert reply.status_code == 200 and name in reply.headers["content-disposition"]
        (tmp_path / name).write_bytes(reply.content)
    two = ana.get(f"{project}/tests/export/csv", params={"numbers": "2,3"}).content.decode("utf-8-sig")
    assert [row[1] for row in csv.reader(io.StringIO(two))][1:] == [
        c["title"] for c in ana.get(f"{project}/tests").json()[1:3]
    ]
    if folder := os.environ.get("QAMIND_KEEP_EXPORTS"):
        for f in tmp_path.iterdir():
            (Path(folder) / f.name).write_bytes(f.read_bytes())
    assert "'=1+1" in (tmp_path / "test-cases.csv").read_text(encoding="utf-8")
    compile((tmp_path / "test_browser.py").read_text(encoding="utf-8"), "test_browser.py", "exec")
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "test_api.py"],
        cwd=tmp_path, env=os.environ | {"API_URL": demo, "QA_TOKEN": "demo-token"}, capture_output=True, text=True,
    )  # fmt: skip
    assert "3 failed, 25 passed" in done.stdout, done.stdout[-3000:]


def test_spreadsheet_has_the_agreed_columns(person):
    ana = person("Ana")
    project = ana.project()
    case = {
        "title": "Send money", "description": "The main path", "category": "functional", "priority": "high",
        "preconditions": ["Signed in", "Has a payee"], "steps": ["Open Send", "Confirm"],
        "test_data": [{"name": "Amount", "value": "25"}], "expected": "It is sent", "actual": "-1 on the balance",
    }  # fmt: skip
    assert ana.post(f"{project}/tests", json=case).status_code == 201
    ana.post(f"{project}/tests", json=browser_test("Opens", 'open "/"', 'see text "x"'))
    sheet = ana.get(f"{project}/tests/export/csv").content.decode("utf-8-sig")
    header, manual, browser = csv.reader(io.StringIO(sheet))
    assert header == ["Priority", "Test Scenario", "Descriptions", "Preconditions", "Test Steps",
                      "Expected Result", "Actual Result"]  # fmt: skip
    assert manual == ["High", "Send money", "The main path", "Signed in\nHas a payee",
                      "1. Open Send\n2. Confirm\nTest data:\nAmount: 25", "It is sent", "'-1 on the balance"]  # fmt: skip
    assert browser[4] == '1. open "/"\n2. see text "x"'


def test_changed_secret_key_loses_variables_quietly():
    assert read_variables("not something we encrypted") == {}


def test_report_escapes_and_stays_small(monkeypatch):
    evil = "<script>alert(1)</script>\x00"
    answer = {"status": 500, "headers": {}, "body": evil, "ms": 5}
    call = {"method": "GET", "url": f"http://x/{evil}", "headers": {"X": evil}, "body": None}
    results = [
        TestResult(number=n, title=evil, category="functional", outcome=outcome, attempts=1, message=evil,
                   duration_ms=5, detail={"request": call, "response": answer}, files=["screenshot.png"])
        for n, outcome in enumerate(["passed", "skipped", "failed"])
    ]  # fmt: skip
    run = TestRun(number=1, status="done", created_at=now(), results=results)
    monkeypatch.setattr(report, "_MAX_SCREENSHOTS", 10)
    page = report.to_html(run, evil, "http://qamind", lambda r: b"12345678")
    assert "<script" not in page and "\x00" not in page and "&lt;script&gt;" in page
    assert page.count("data:image/png") == 1 and "2 screenshots were left out" in page
    assert "50% passed" in page, "skipped tests don't count"
    assert page.index('class="box test failed"') < page.index('class="box test passed"')
    assert "No test was carried out" in report.to_html(
        TestRun(number=2, status="cancelled", created_at=now(), results=[]),
        "P",
        "http://qamind",
        lambda r: None,
    )
