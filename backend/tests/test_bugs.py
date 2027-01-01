"""Failure investigation, bug reports and duplicates. Runs are written straight into the database."""

import base64
import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit

import pytest

from app import storage, trackers
from app.agents.failures import evidence, rules, similar
from app.agents.failures.graph import check_evidence
from app.agents.failures.schema import Finding
from app.db import new_session
from app.models import Outcome, RunStatus, TestResult, TestRun
from app.testing.script import ApiScript, BrowserScript
from tests.test_design import PICTURES
from tests.test_model import model  # noqa: F401  (a fixture)

PNG = PICTURES[0].read_bytes()


def api_result(title, status, wanted, path="/api/transfers", method="POST", category="boundary", **extra):
    script = ApiScript(method=method, path=path, expect={"status": wanted}).model_dump(mode="json")
    detail = {
        "request": {"method": method, "url": f"http://bank.example{path}", "headers": {"Authorization": "Bearer {{token}}"},
                    "body": {"amount": 5000.01}},
        "response": {"status": status, "headers": {}, "body": '{"id": 7, "status": "sent"}', "ms": 12},
    }  # fmt: skip
    message = f"The status is {status}, not {' or '.join(map(str, wanted))}."
    return {"title": title, "category": category, "script": script, "detail": detail,
            "outcome": Outcome.failed, "attempts": 2, "message": message} | extra  # fmt: skip


def browser_result(title, *lines, message, failed_at, network=(), console=(), **extra):
    script = BrowserScript(lines=list(lines))
    steps = [
        {
            "line": x,
            "ms": 5,
            "status": "passed" if n < failed_at else "failed" if n == failed_at else "waiting",
        }
        for n, x in enumerate(script.lines)
    ]
    steps[failed_at]["error"] = message
    page = {
        "url": "http://bank.example/send",
        "title": "Bank",
        "outline": '- heading "Transfer sent"',
        "ready_ms": 40,
    }
    detail = {"steps": steps, "network": list(network), "console": list(console), "page": page}
    return {"title": title, "category": "functional", "script": script.model_dump(), "detail": detail,
            "outcome": Outcome.failed, "attempts": 1, "message": message, "files": ["screenshot.png"]} | extra  # fmt: skip


LIMIT = api_result("POST /api/transfers refuses amount above 5000", 201, [400, 422])
OPEN = [
    api_result(
        f"GET /api/transfers/{{id}} refuses {x}", 200, [401, 403], "/api/transfers/1", "GET", "security"
    )
    for x in ("requests without sign-in", "wrong credentials")
]
FEE = browser_result("The confirmation shows the fee", 'open "/"', 'click button "Send"', 'see text "Fee"',
                     message="There is no text “Fee” on the page.", failed_at=2)  # fmt: skip
MISSING = api_result("Get a payee", 0, [200], detail={}, outcome=Outcome.blocked,
                     message="Set a value for payee_id under “Where tests run”.")  # fmt: skip
SHAKY = api_result("List payees", 200, [200], "/api/payees", "GET", "functional", outcome=Outcome.passed, message=None,
                   detail={"earlier": ["The answer took 2400 ms, longer than 2000 ms."]})  # fmt: skip


def add_run(project, *results, number=1):
    project_id = uuid.UUID(project.split("/")[-1])
    with new_session() as db:
        run = TestRun(id=uuid.uuid4(), project_id=project_id, number=number, status=RunStatus.done,
                      app_url="http://bank.example", api_url="http://bank.example/api")  # fmt: skip
        for n, r in enumerate(results):
            row = TestResult(id=uuid.uuid4(), position=n, number=n + 1, **r)
            run.results.append(row)
            for name in r.get("files", []):
                storage.put(f"{run.folder}{row.id}/{name}", PNG)
        db.add(run)
        db.commit()
        return f"{project}/runs/{run.id}"


def investigate(who, run, run_jobs):
    reply = who.post(f"{run}/investigations")
    assert reply.status_code == 202, reply.text
    run_jobs()
    done = who.get(f"{run}/investigations/latest").json()
    assert done["status"] == "ready", done
    return done


def as_failure(result, **extra):
    fields = {k: v for k, v in result.items() if k not in {"script", "message"}}
    kind = ApiScript if result["script"]["type"] == "api" else BrowserScript
    return evidence.Failure(
        **{
            "id": "x",
            "number": 1,
            "files": [],
            "message": result["message"] or "",
            "script": kind(**result["script"]),
        }
        | fields
        | extra
    )


def test_groups_and_rules():
    server_error = {"method": "GET", "url": "http://bank.example/api/rates/17?x=1", "status": 500}
    broken = [
        browser_result(t, 'open "/"', 'see text "Rate"', message="m", failed_at=1, network=[server_error])
        for t in ("Rates", "Send in dollars")
    ]
    failures = [as_failure(r) for r in (LIMIT, *OPEN, FEE, MISSING, SHAKY, *broken)]
    groups = evidence.group(failures)
    assert [len(f) for _, f in groups] == [1, 2, 1, 1, 1, 2]
    findings = [rules.investigate(f) for _, f in groups]
    assert [f.verdict for f in findings] == [
        "defect",
        "defect",
        "defect",
        "environment",
        "unstable",
        "defect",
    ]
    assert "accepts a request that it should refuse" in findings[0].root_cause
    assert "GET /api/rates/*" in findings[5].title
    other = as_failure(LIMIT, title="POST /api/transfers refuses payee_id missing")
    assert evidence.signature(other) != groups[0][0], "two missing checks on one operation are two defects"
    expired = rules.investigate([as_failure(api_result("List", 401, [200]))])
    assert expired.verdict == "environment" and "token" in expired.root_cause
    renamed = browser_result(
        "Pay", 'open "/"', 'click button "Pay"', 'see text "x"', message="m", failed_at=1
    )
    assert rules.investigate([as_failure(renamed)]).verdict == "test"


def test_evidence_must_be_in_the_record():
    finding = Finding(verdict="defect", title="t", root_cause="c", confidence=95, suggested_fix="f", evidence=[
        {"source": "answer", "quote": '"status": "sent"'}, {"source": "console", "quote": "NullPointerException"}])  # fmt: skip
    checked = check_evidence(finding, [as_failure(LIMIT)], [])
    assert [e.source for e in checked.evidence] == ["answer"] and checked.confidence == 95
    invented = finding.model_copy(update={"evidence": finding.evidence[1:]})
    assert check_evidence(invented, [as_failure(LIMIT)], []).confidence == 50


def test_words_in_common():
    new = ("POST /api/transfers refuses amount above 5000: The status is 201, not 422",
           "The server accepts a request that it should refuse, so a check on the input is missing.")  # fmt: skip
    same = similar.probability(
        *new, "Transfers above 5000 are accepted", "POST /api/transfers with amount 5000.01 gives status 201"
    )
    related = similar.probability(*new, "Transfer history is slow", "GET /api/history takes 9 seconds")
    unrelated = similar.probability(
        *new, "Logo is blurry on the login page", "On retina screens the logo looks bad"
    )
    short = similar.probability(
        "Confirmation has no fee", "There is no text Fee on the page after sending 25 to Oak Street Dental",
        "The fee is not shown", 'There is no text “Fee” on the page. choose "Oak Street Dental" fill "Amount" with "25" click "Send"',
    )  # fmt: skip
    assert short >= 40
    assert same >= 60 > 30 > max(related, unrelated), (same, related, unrelated)


def test_from_run_to_bugs(person, run_jobs):
    ana = person("Ana")
    project = ana.project()
    run = add_run(project, LIMIT, *OPEN, FEE, MISSING, SHAKY)
    done = investigate(ana, run, run_jobs)
    assert done["engine"] == "rules"
    problems = done["result"]["problems"]
    assert [p["verdict"] for p in problems] == ["defect", "defect", "defect", "environment", "unstable"]
    assert [p["bug_number"] for p in problems] == [1, 2, 3, None, None]
    assert [s["name"] for s in done["steps"]][-2:] == ["report", "compare"]

    listed = ana.get(f"{project}/bugs").json()
    assert [(b["number"], b["status"], b["severity"]) for b in listed] == [
        (3, "draft", "medium"), (2, "draft", "high"), (1, "draft", "medium")]  # fmt: skip
    limit, auth, fee = (ana.get(f"{project}/bugs/{b['id']}").json() for b in reversed(listed))
    assert "5000.01" in limit["logs"] and "http://bank.example/api" in limit["environment"]
    assert len(auth["tests"]) == 2, "one report for both tests"
    assert fee["steps"][-1] == 'see text "Fee"' and fee["files"] == ["screenshot.png"]
    assert "Chromium, window 1280x800" in fee["environment"]
    picture = f"{project}/bugs/{fee['id']}/files/screenshot.png"
    text = ana.get(f"{project}/bugs/{fee['id']}/export.md").text
    assert "## Steps to reproduce" in text and "40% sure" in text

    again = investigate(ana, run, run_jobs)["result"]["problems"]
    assert len(ana.get(f"{project}/bugs").json()) == 3, "investigating twice reports nothing twice"
    assert {p["known"] for p in again if p["bug_id"]} == {"open"}
    assert ana.get(f"{project}/bugs/{limit['id']}").json()["occurrences"] == 1

    ana.put(f"{project}/bugs/{limit['id']}/status", json={"status": "fixed"})
    ana.put(f"{project}/bugs/{fee['id']}/status", json={"status": "rejected"})
    later = investigate(ana, add_run(project, LIMIT, OPEN[0], FEE, number=2), run_jobs)["result"]["problems"]
    assert [p["known"] for p in later] == ["returned", "open", "rejected"]
    limit = ana.get(f"{project}/bugs/{limit['id']}").json()
    assert (limit["status"], limit["occurrences"], limit["last_run_number"]) == ("confirmed", 2, 2)

    assert ana.delete(run).status_code == 204
    assert ana.get(picture).content == PNG, "a report keeps its own files"
    assert ana.delete(f"{project}/bugs/{fee['id']}").status_code == 204
    assert ana.get(picture).status_code == 404
    assert ana.delete(project).status_code == 204


FINDING = {"verdict": "defect", "title": "No upper limit", "root_cause": "The limit is not checked.", "confidence": 90,
           "evidence": [{"source": "answer", "quote": '"status": "sent"'}], "suggested_fix": "Check it."}  # fmt: skip


def draft(*failures, title="Transfers above 5,000 EUR are accepted"):
    return {"failures": list(failures), "title": title, "severity": "critical", "priority": "high",
            "steps": ["Send it"], "expected": "Refused", "actual": "Sent"}  # fmt: skip


def test_with_a_model(model, person, run_jobs):  # noqa: F811
    ana = person("Ana")
    project = ana.project()
    old = {
        "title": "Transfer limit is ignored",
        "severity": "high",
        "priority": "high",
        "actual": "Transfers above 5000 pass",
    }
    old_id = ana.post(f"{project}/bugs", json=old).json()["id"]
    wrong_test = FINDING | {"verdict": "test"}
    model.replies = [(FINDING, "end_turn"), (FINDING, "end_turn"), (wrong_test, "end_turn"),
                     ({"bugs": [draft(1, 9), draft(1)]}, "end_turn"),
                     ({"comparisons": [{"report": 1, "issue": 1, "probability": 93, "reason": "Same limit."},
                                       {"report": 1, "issue": 40, "probability": 99, "reason": "?"}]}, "end_turn")]  # fmt: skip
    done = investigate(ana, add_run(project, LIMIT, OPEN[0], FEE, MISSING), run_jobs)
    assert not model.replies, "the missing variable needs no model"
    problems = done["result"]["problems"]
    assert [p["verdict"] for p in problems] == ["defect", "defect", "test", "environment"]
    assert [p["bug_number"] for p in problems] == [2, 3, None, None], (
        "a defect that the model left out is reported too"
    )
    bug = ana.get(f"{project}/bugs/{problems[0]['bug_id']}").json()
    assert bug["severity"] == "critical" and bug["duplicate"] == 93
    assert [(m["key"], m["id"]) for m in bug["matches"]] == [("BUG-1", old_id)], "made-up issues are dropped"
    asked = [r["body"]["messages"][0]["content"] for r in model.requests]
    assert "5000.01" in asked[0]
    assert [b["type"] for b in asked[2]] == ["text", "image", "text"], "the model sees the screenshot"

    model.replies = [({"comparisons": []}, "end_turn")]
    checked = ana.post(f"{project}/bugs/{old_id}/duplicates").json()
    assert checked["matches"] == []


def test_access(person, run_jobs):
    owner, viewer, stranger = (person(n) for n in ("Olga", "Vi", "Sam"))
    project = owner.project()
    owner.post(f"{project}/members", json={"email": viewer.email, "role": "viewer"})
    run = add_run(project, LIMIT)
    assert viewer.post(f"{run}/investigations").status_code == 403
    assert stranger.post(f"{run}/investigations").status_code == 404
    other = stranger.project()
    assert stranger.post(f"{other}/runs/{run.split('/')[-1]}/investigations").status_code == 404
    good = {"title": "T", "severity": "low", "priority": "low"}
    assert viewer.post(f"{project}/bugs", json=good).status_code == 403
    bug = owner.post(f"{project}/bugs", json=good).json()
    assert viewer.get(f"{project}/bugs/{bug['id']}").status_code == 200
    assert stranger.get(f"{other}/bugs/{bug['id']}").status_code == 404
    assert owner.put(f"{project}/bugs/{bug['id']}", json=good | {"severity": "awful"}).status_code == 422
    clean = add_run(project, api_result("Fine", 200, [200], outcome=Outcome.passed, attempts=1), number=2)
    assert owner.post(f"{clean}/investigations").status_code == 409
    tracker = {"kind": "github", "address": "https://github.com/a/b", "token": "secret-token"}
    assert viewer.put(f"{project}/tracker", json=tracker).status_code == 403
    assert owner.post(f"{project}/bugs/{bug['id']}/send").status_code == 409


# --- Trackers ---------------------------------------------------------------------------------------------


@pytest.fixture
def site(monkeypatch):
    """A server that answers as GitHub, Jira and Azure DevOps do. `routes` maps “METHOD /path” to an answer."""

    class Fake:
        routes: dict = {}
        requests: list = []

    fake = Fake()
    fake.routes, fake.requests = {}, []

    class Handler(BaseHTTPRequestHandler):
        def _answer(self):
            body = self.rfile.read(int(self.headers.get("content-length") or 0))
            fake.requests.append((self.command, self.path, dict(self.headers.items()), body))
            status, answer = fake.routes.get(f"{self.command} {urlsplit(self.path).path}", (404, {}))
            if callable(answer):
                answer = answer(body)
            data = json.dumps(answer).encode()
            self.send_response(status)
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = _answer

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    fake.url = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(trackers, "SCHEMES", {"http"})
    yield fake
    server.shutdown()


def connect(ana, base, run_jobs, **body):
    reply = ana.put(f"{base}/tracker", json={"token": "secret-token"} | body)
    assert reply.status_code == 200, reply.text
    run_jobs()
    found = ana.get(f"{base}/tracker")
    assert "secret-token" not in found.text
    return found.json()


def one_bug(ana, project, run_jobs):
    investigate(ana, add_run(project, FEE), run_jobs)
    (bug,) = ana.get(f"{project}/bugs").json()
    return f"{project}/bugs/{bug['id']}"


def test_addresses():
    k = trackers.TrackerKind
    assert trackers.parse_address(k.github, "https://github.com/acme/shop.git/issues") == (
        "https://github.com",
        "acme/shop",
    )
    assert trackers.parse_address(k.jira, "https://acme.atlassian.net/jira/x", "pay") == (
        "https://acme.atlassian.net",
        "PAY",
    )
    assert trackers.parse_address(k.azure, "https://dev.azure.com/acme/My%20Shop/_workitems") == (
        "https://dev.azure.com/acme",
        "My Shop",
    )
    for bad in ("http://github.com/a/b", "https://github.com/a", "nonsense", "https://localhost:5432/a/b"):
        with pytest.raises(trackers.PermanentError):
            trackers.parse_address(k.github, bad)


def test_github(person, run_jobs, site):
    ana = person("Ana")
    project = ana.project()
    issue = {"number": 12, "title": "Fee missing after a transfer", "state": "closed", "html_url": "https://x/12",
             "body": 'The confirmation shows no text "Fee" on the page after click button "Send"'}  # fmt: skip
    site.routes = {
        "GET /api/v3/repos/acme/bank/issues": (200, [issue, issue | {"number": 13, "pull_request": {}}])
    }
    tracker = connect(ana, project, run_jobs, kind="github", address=f"{site.url}/acme/bank")
    assert tracker["status"] == "ready" and tracker["issues"] == 1, tracker
    assert site.requests[0][2]["Authorization"] == "Bearer secret-token"
    bug = one_bug(ana, project, run_jobs)
    (match,) = ana.get(bug).json()["matches"]
    assert (match["key"], match["kind"], match["state"], match["url"]) == (
        "#12",
        "issue",
        "closed",
        "https://x/12",
    )

    site.routes["POST /api/v3/repos/acme/bank/issues"] = (201, {"number": 14, "html_url": "https://x/14"})
    sent = ana.post(f"{bug}/send").json()
    assert (
        sent["bug"]["external_key"] == "#14"
        and sent["bug"]["status"] == "confirmed"
        and "by hand" in sent["note"]
    )
    body = json.loads(site.requests[-1][3])
    assert "## Steps to reproduce" in body["body"]
    assert ana.post(f"{bug}/send").status_code == 409, "never sent twice"

    site.routes["GET /api/v3/repos/acme/bank/issues"] = (401, {})
    ana.post(f"{project}/tracker/sync")
    run_jobs()
    assert "refused the token" in ana.get(f"{project}/tracker").json()["error"]
    assert ana.delete(f"{project}/tracker").status_code == 204
    assert ana.get(f"{project}/tracker").json() is None


def test_jira(person, run_jobs, site):
    ana = person("Ana")
    project = ana.project()
    text = {
        "type": "doc",
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Logo is blurry"}]}],
    }

    def search(body):
        first = "nextPageToken" not in json.loads(body)
        key = "PAY-2" if first else "PAY-1"
        page = {
            "issues": [
                {"key": key, "fields": {"summary": "Logo", "description": text, "status": {"name": "Done"}}}
            ]
        }
        return page | ({"nextPageToken": "t"} if first else {"isLast": True})

    site.routes = {"POST /rest/api/3/search/jql": (200, search)}
    refused = {"kind": "jira", "address": site.url, "project": "PAY", "token": "secret-token"}
    assert "email" in ana.put(f"{project}/tracker", json=refused).json()["detail"]
    tracker = connect(
        ana, project, run_jobs, kind="jira", address=site.url, project="PAY", email="a@b.example"
    )
    assert tracker["issues"] == 2, tracker
    basic = base64.b64encode(b"a@b.example:secret-token").decode()
    assert site.requests[0][2]["Authorization"] == f"Basic {basic}"
    bug = one_bug(ana, project, run_jobs)
    site.routes["POST /rest/api/3/issue"] = (
        400,
        {"errorMessages": [], "errors": {"issuetype": "Specify a valid type"}},
    )
    failed = ana.post(f"{bug}/send")
    assert failed.status_code == 502 and "Specify a valid type" in failed.json()["detail"]
    site.routes["POST /rest/api/3/issue"] = (201, {"key": "PAY-3"})
    site.routes["POST /rest/api/3/issue/PAY-3/attachments"] = (200, [])
    sent = ana.post(f"{bug}/send").json()
    assert sent["note"] is None and sent["bug"]["external_url"] == f"{site.url}/browse/PAY-3"
    fields = json.loads(site.requests[-2][3])["fields"]
    assert fields["project"] == {"key": "PAY"} and fields["description"]["type"] == "doc"
    assert PNG[:20] in site.requests[-1][3] and site.requests[-1][2]["X-Atlassian-Token"] == "no-check"


def test_azure(person, run_jobs, site):
    ana = person("Ana")
    project = ana.project()
    fields = {
        "System.Title": "Old",
        "System.State": "New",
        "Microsoft.VSTS.TCM.ReproSteps": "<p>a &amp; b</p>",
    }
    base = "/acme/My%20Bank/_apis/wit"
    site.routes = {
        f"POST {base}/wiql": (200, {"workItems": [{"id": 5}]}),
        f"POST {base}/workitemsbatch": (200, {"value": [{"id": 5, "fields": fields}]}),
        f"POST {base}/attachments": (201, {"url": "https://files/1"}),
        f"POST {base}/workitems/$Bug": (200, {"id": 6}),
    }
    tracker = connect(ana, project, run_jobs, kind="azure", address=f"{site.url}/acme/My%20Bank")
    assert tracker["issues"] == 1 and tracker["place"] == "My Bank", tracker
    sent = ana.post(f"{one_bug(ana, project, run_jobs)}/send").json()
    assert sent["bug"]["external_url"] == f"{site.url}/acme/My%20Bank/_workitems/edit/6"
    values = {p["path"]: p["value"] for p in json.loads(site.requests[-1][3])}
    assert values["/fields/Microsoft.VSTS.Common.Severity"] == "3 - Medium"
    assert values["/relations/-"]["url"] == "https://files/1"
    assert site.requests[-1][2]["Content-Type"] == "application/json-patch+json"


def test_sections_cannot_break_out():
    parts = [("Logs", "code", "a\n````\n# b"), ("Text", "text", "<script>x</script>")]
    assert "`````\na" in trackers.to_markdown(parts)
    assert "<script>" not in trackers._html(parts)
