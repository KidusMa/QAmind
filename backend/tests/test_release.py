"""Regression planning, build pipelines, the dashboard, and feedback to the agents."""

import json
import os
import subprocess
import sys
import threading
import time

import pytest
import uvicorn

from app import changes, learning
from app.agents.regression import diff, prompts, rules
from app.agents.regression.schema import Candidate, ChangeRisk
from app.errors import PermanentError
from tests.test_model import model  # noqa: F401  (a fixture)
from tests.test_testing import demo, finish, upload_api, with_demo  # noqa: F401  (demo is a fixture)

LIMIT = """\
diff --git a/bank/transfers.py b/bank/transfers.py
index 1111111..2222222 100644
--- a/bank/transfers.py
+++ b/bank/transfers.py
@@ -10,4 +10,4 @@ def create_transfer(payee_id, amount):
     @app.post("/api/transfers")
-    if amount > LIMIT:
--- old comment that looks like a header
+    if amount >= LIMIT:
++++ and another one
     return save(amount)
"""
MIXED = """\
diff --git a/.env b/.env
--- a/.env
+++ b/.env
@@ -1 +1 @@
-API_SECRET=old-secret
+API_SECRET=new-secret
diff --git a/package.json b/package.json
--- a/package.json
+++ b/package.json
@@ -3,3 +3,3 @@
   "dependencies": {
-    "left-pad": "^1.2.0",
+    "left-pad": "^2.0.0",
+    "tiny": "1.0.0"
   }
diff --git a/src/old name.ts b/src/new name.ts
similarity index 100%
rename from src/old name.ts
rename to src/new name.ts
diff --git a/logo.png b/logo.png
new file mode 100644
index 000..111
Binary files /dev/null and b/logo.png differ
diff --git a/db/migrations/7_limits.sql b/db/migrations/7_limits.sql
new file mode 100644
--- /dev/null
+++ b/db/migrations/7_limits.sql
@@ -0,0 +1 @@
+alter table limits add daily int;
\\ No newline at end of file
"""
DOCS = "--- a/README.md\n+++ b/README.md\n@@ -1 +1 @@\n-old\n+transfers and limits\n"


def test_reading_diffs():
    (f,) = diff.parse(LIMIT)
    assert (f.path, f.status, f.kind, f.added, f.removed) == ("bank/transfers.py", "changed", "code", 2, 2)
    assert f.places == ["def create_transfer(payee_id, amount):"]
    files = {f.path: f for f in diff.parse(MIXED)}
    assert {p: (f.status, f.kind) for p, f in files.items()} == {
        ".env": ("changed", "settings"),
        "package.json": ("changed", "dependencies"),
        "src/new name.ts": ("renamed", "code"),
        "logo.png": ("added", "code"),
        "db/migrations/7_limits.sql": ("added", "database"),
    }
    assert files["src/new name.ts"].old_path == "src/old name.ts"
    assert diff.dependencies(list(files.values())) == [
        {"name": "left-pad", "old": "1.2.0", "new": "2.0.0"},
        {"name": "tiny", "old": None, "new": "1.0.0"},
    ]
    kept = diff.without_secrets(MIXED, list(files.values()))
    assert "secret" not in kept.lower() and "left-pad" in kept
    assert "secret" not in prompts.show_diff(list(files.values()))[0].lower()
    assert [f.path for f in diff.parse(kept)] == list(files), "what is stored can be read again"
    plain = "--- .env\n+++ .env\n@@ -1 +1 @@\n-A=secret\n+A=secret2\n" + DOCS
    assert "secret" not in diff.without_secrets(plain, diff.parse(plain))
    (f,) = diff.parse(DOCS.replace("\n", "\r\n"))
    assert f.kind == "docs" and f.added == 1
    with pytest.raises(PermanentError):
        diff.parse("hello\n")


def candidate(number, title, **extra):
    fields = {"id": str(number), "category": "functional", "priority": "low", "type": "manual", "text": ""}
    return Candidate(**fields | {"number": number, "title": title} | extra)


def test_rules_choose_and_explain():
    files = diff.parse(LIMIT)
    tests = [
        candidate(1, "Payees are listed", type="api", path="/api/payees"),
        candidate(
            2,
            "Transfer above the limit is refused",
            type="api",
            method="POST",
            path="/api/transfers",
            priority="high",
        ),
        candidate(3, "Language can be changed"),
        candidate(4, "Rates load", failed_with=["bank/transfers.py"]),
        candidate(5, "Transfer amount", type="api", path="/api/transfers/{id}/undo"),
        candidate(6, "Transfers are listed", type="api", method="GET", path="/api/transfers"),
        candidate(7, "One transfer", type="api", method="POST", path="/api/transfers/{id}"),
    ]
    scores = rules.score_tests(files, tests)
    assert scores[2][0] >= 50 and "is about POST /api/transfers" in scores[2][1][0]
    assert scores[3] == (0, []) and scores[1][0] < 25
    assert scores[4][0] >= 40 and "transfers.py changed" in scores[4][1][0]
    assert "about" not in scores[5][1][0], "another address below the same one"
    assert scores[6][0] < 50 and "close to the change" in scores[6][1][0], "reading isn't sending"
    assert scores[7][0] < 50, "one transfer isn't the list of them"
    risk = rules.risk_of(
        files, [], tests, [ChangeRisk(kind="business", title="Limit is off by one", severity="high")]
    )
    assert risk.score == sum(f.points for f in risk.factors)
    assert {"Touches money", "Limit is off by one", "Earlier changes to the same files made tests fail"} <= {
        f.title for f in risk.factors
    }
    planned = rules.prioritize(tests, scores, risk, True)
    assert planned[0].number == 2 and planned[-1].level == "optional"
    nothing = rules.score_tests(diff.parse(DOCS), tests)
    assert all(score == 0 for score, _ in nothing.values())
    assert rules.risk_of(diff.parse(DOCS), [], tests, []).score == 0


def plan(who, project, run_jobs, text=LIMIT, title="Raise the limit"):
    reply = who.post(f"{project}/changes", json={"title": title, "diff": text})
    assert reply.status_code == 202, reply.text
    run_jobs()
    done = who.get(f"{project}/changes/{reply.json()['id']}").json()
    assert done["plan"]["status"] == "ready", done["plan"]
    return done


def bank(person, demo, run_jobs):  # noqa: F811
    ana, project = with_demo(person, demo)
    document = upload_api(ana, project)
    run_jobs()
    ana.post(f"{project}/tests/generate", json={"document_id": document})
    run_jobs()
    return ana, project


def test_from_change_to_release(person, run_jobs, demo):  # noqa: F811
    ana, project = bank(person, demo, run_jobs)
    empty = ana.get(f"{project}/dashboard").json()
    assert empty["verdict"] == "unknown" and empty["runs"] == [] and empty["coverage"] is None

    change = plan(ana, project, run_jobs)
    result = change["plan"]["result"]
    assert [s["name"] for s in change["plan"]["steps"]] == [
        "read_change",
        "gather_context",
        "impact",
        "prioritize",
    ]
    must = [t for t in result["tests"] if t["level"] == "must"]
    assert must and all("POST /api/transfers" in t["title"] for t in must)
    assert len(result["tests"]) == 28 and result["tests"][-1]["level"] != "must"

    ids = [t["id"] for t in must][::-1]
    path, run, results = finish(ana, project, run_jobs, ids, include_changes=True, change_id=change["id"])
    numbers = {t["id"]: t["number"] for t in must}
    assert [r["number"] for r in results] == [numbers[i] for i in ids], "tests run in the order of the plan"
    assert run["change_id"] == change["id"] and run["counts"]["failed"] >= 1
    assert [r["id"] for r in ana.get(f"{project}/changes/{change['id']}").json()["runs"]] == [run["id"]]

    # The next change to the same file puts first what failed, whatever the words say.
    other = LIMIT.replace("/api/transfers", "/x").replace("amount", "z").replace("LIMIT", "y")
    again = plan(ana, project, run_jobs, other, "Something else")["plan"]["result"]
    first = again["tests"][0]
    assert "Failed before when transfers.py changed" in first["reasons"], first
    assert any("made tests fail" in f["title"] for f in again["risk"]["factors"])

    ana.post(f"{path}/investigations")
    run_jobs()
    board = ana.get(f"{project}/dashboard").json()
    assert board["verdict"] == "not_ready"
    assert board["runs"][0]["failed"] == run["counts"]["failed"]
    assert board["failures"] and board["change"]["number"] == 2 and board["open_bugs"] >= 1
    assert board["defects"][-1]["found"] == board["defects"][-1]["open"] == board["open_bugs"]
    bugs = ana.get(f"{project}/bugs").json()
    ana.put(f"{project}/bugs/{bugs[0]['id']}/status", json={"status": "rejected"})
    board = ana.get(f"{project}/dashboard").json()
    assert board["defects"][-1]["closed"] == 1
    assert {"agent": "bug_reports", "right": 0, "wrong": 1} in board["agreement"]
    ana.put(f"{project}/bugs/{bugs[0]['id']}/status", json={"status": "confirmed"})
    assert ana.get(f"{project}/dashboard").json()["defects"][-1]["closed"] == 0

    assert ana.delete(f"{project}/changes/{change['id']}").status_code == 204
    assert ana.get(path).json()["change_id"] is None, "the run stays"
    assert len(ana.get(f"{project}/changes").json()) == 1


IMPACT = {
    "summary": "The limit is checked differently.",
    "areas": [{"name": "Sending money", "effect": "Amounts at the limit.", "files": ["bank/transfers.py", "made/up.py"]}],
    "risks": [{"kind": "business", "title": "Payments at the limit are refused", "severity": "high"}],
    "tests": [{"test": 2, "relevance": 95, "reason": "It sends exactly the limit."}, {"test": 99, "relevance": 90, "reason": "?"}],
    "gaps": [{"title": "A transfer of exactly 5,000 EUR is sent", "reason": "The comparison changed."}],
}  # fmt: skip


def test_with_a_model_and_feedback(model, person, run_jobs):  # noqa: F811
    ana = person("Ana")
    project = ana.project()
    for title in ("Language can be changed", "Exactly the limit"):
        ana.post(f"{project}/tests", json={"title": title, "category": "functional", "priority": "low"})
    model.replies = [(IMPACT, "end_turn")]
    result = plan(ana, project, run_jobs)["plan"]["result"]
    assert [t["number"] for t in result["tests"]] == [2, 1] and result["tests"][0]["level"] == "must"
    assert result["tests"][0]["reasons"] == ["It sends exactly the limit."]
    assert result["areas"][0]["files"] == ["bank/transfers.py"], (
        "files that aren't in the change are left out"
    )
    assert "team_feedback" not in json.dumps(model.requests)

    said = {
        "agent": "regression",
        "subject": "TC-2 must run for transfers.py",
        "right": False,
        "note": "We test limits by hand.",
    }
    assert ana.put(f"{project}/feedback", json=said).status_code == 200
    ana.put(f"{project}/feedback", json=said | {"subject": "tc-2 must run  for transfers.py"})
    (kept,) = ana.get(f"{project}/feedback").json()
    assert kept["about"] == learning.about(said["subject"]), "saying it again changes the first judgement"
    ana.put(f"{project}/feedback", json=said | {"agent": "requirements", "subject": "Unrelated", "note": ""})
    model.replies = [(IMPACT, "end_turn")]
    plan(ana, project, run_jobs)
    asked = json.dumps(model.requests[-1]["body"]["messages"])
    assert "We test limits by hand." in asked and "Unrelated" not in asked
    assert {a["agent"]: a["wrong"] for a in ana.get(f"{project}/dashboard").json()["agreement"]} == {
        "regression": 1,
        "requirements": 1,
    }
    ana.delete(f"{project}/feedback/{kept['id']}")
    assert len(ana.get(f"{project}/feedback").json()) == 1


def test_severity_is_a_lesson(person, run_jobs):
    from app.db import new_session
    from app.models import Agent, Bug

    ana = person("Ana")
    project = ana.project()
    body = {"title": "Fee is missing", "severity": "low", "priority": "low"}
    bug = ana.post(f"{project}/bugs", json=body).json()
    ana.put(f"{project}/bugs/{bug['id']}", json=body | {"severity": "high"})
    assert ana.get(f"{project}/feedback").json() == [], "a person's own bug teaches nothing"
    with new_session() as db:
        row = db.get_one(Bug, bug["id"])
        row.engine = "some-model"
        db.commit()
        ana.put(f"{project}/bugs/{bug['id']}", json=body | {"severity": "critical"})
        text = learning.lessons(db, row.project_id, Agent.failures)
    assert "had the severity high" in text and "made it critical" in text
    assert ana.get(f"{project}/dashboard").json()["agreement"] == [
        {"agent": "bug_reports", "right": 1, "wrong": 0}
    ]


def test_access(person, run_jobs):
    ana, ben, eve = person("Ana"), person("Ben"), person("Eve")
    project = ana.project()
    ana.post(f"{project}/members", json={"email": ben.email, "role": "viewer"})
    change = plan(ana, project, run_jobs)
    key = ana.post(f"{project}/keys", json={"name": "GitHub"}).json()
    assert key["token"].startswith("qam_")
    assert "token" not in ana.get(f"{project}/keys").text
    for path in ("dashboard", "changes", f"changes/{change['id']}", "feedback", "release-gate"):
        assert ben.get(f"{project}/{path}").status_code == 200
        assert eve.get(f"{project}/{path}").status_code == 404
    assert ben.get(f"{project}/keys").status_code == 403
    assert ben.post(f"{project}/changes", json={"diff": LIMIT}).status_code == 403
    assert (
        ben.put(f"{project}/feedback", json={"agent": "failures", "subject": "x", "right": True}).status_code
        == 403
    )
    gate = {"pass_rate": 90, "severity": "critical"}
    assert ben.put(f"{project}/release-gate", json=gate).status_code == 403
    assert (
        ana.put(f"{project}/release-gate", json=gate).json()
        == gate
        == ana.get(f"{project}/release-gate").json()
    )
    assert ana.post(f"{project}/changes", json={"diff": "x", "url": "https://x"}).status_code == 422
    assert ana.post(f"{project}/changes", json={"diff": "not a diff"}).status_code == 422

    # A key opens its own project's pipeline addresses, and nothing else.
    bearer = {"Authorization": f"Bearer {key['token']}"}
    other = eve.project()
    theirs = plan(eve, other, run_jobs)
    assert ben.get(f"/ci/changes/{change['id']}", headers=bearer).json()["status"] == "ready"
    assert ben.get(f"/ci/changes/{theirs['id']}", headers=bearer).status_code == 404
    assert ana.get(f"/ci/changes/{change['id']}").status_code == 401, "a sign-in is not a key"
    assert eve.get(f"{project}/dashboard", headers=bearer).status_code == 404
    assert eve.post("/ci/runs", json={"change_id": theirs["id"]}, headers=bearer).status_code == 404
    assert ana.delete(f"{project}/keys/{key['id']}").status_code == 204
    assert ben.get(f"/ci/changes/{change['id']}", headers=bearer).status_code == 401
    assert "GitHub" in ana.get(f"{project}/activity").text


@pytest.fixture
def server(database):
    """The real API on a port, for the script that pipelines run."""
    from app.main import app

    running = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    while not running.started:
        time.sleep(0.02)
    yield f"http://127.0.0.1:{running.servers[0].sockets[0].getsockname()[1]}"
    running.should_exit = True
    thread.join(5)


def test_pipeline(person, run_jobs, demo, server, tmp_path):  # noqa: F811
    ana, project = bank(person, demo, run_jobs)
    token = ana.post(f"{project}/keys", json={"name": "Build server"}).json()["token"]
    script = tmp_path / "qamind.py"
    script.write_text(ana.get("/ci/client.py").text)
    checkout = tmp_path / "bank"
    (checkout / "bank").mkdir(parents=True)

    def git(*command):
        who = ["-c", "user.name=T", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", *who, *command], cwd=checkout, check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    file = checkout / "bank" / "payees.py"
    file.write_text('@app.get("/api/payees")\ndef payees():\n    return all_payees()\n')
    git("add", "."), git("commit", "-qm", "Start"), git("checkout", "-qb", "work")
    file.write_text('@app.get("/api/payees")\ndef payees():\n    return sorted_payees()\n')
    git("commit", "-qam", "Sort payees")

    def client(*options, key=token):
        summary = tmp_path / "summary.md"
        env = os.environ | {"QAMIND_URL": server, "QAMIND_KEY": key, "GITHUB_STEP_SUMMARY": str(summary)}
        return subprocess.run(
            [sys.executable, str(script), *options],
            cwd=checkout,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    report = tmp_path / "junit.xml"
    chosen = client("--base", "main", "--tests", "must", "--junit", str(report))
    assert chosen.returncode == 0, chosen.stdout + chosen.stderr
    assert "Risk" in chosen.stdout and "Passed. 100% of the tests passed." in chosen.stdout
    assert "/api/payees" in report.read_text() and "above 5000" not in report.read_text()
    everything = client("--tests", "all", "--include-changes", "--investigate", "--retries", "0")
    assert everything.returncode == 1, everything.stdout + everything.stderr
    assert "89% of the tests passed, and this project asks for 100%" in everything.stdout
    assert "above 5000" in everything.stdout and "above 5000" in (tmp_path / "summary.md").read_text()
    run_jobs()
    assert len(ana.get(f"{project}/bugs").json()) == 2, "the investigation wrote drafts"
    ana.put(f"{project}/release-gate", json={"pass_rate": 80, "severity": "high"})
    assert client("--tests", "all", "--include-changes", "--retries", "0").returncode == 0
    wrong = client(key="qam_wrong")
    assert wrong.returncode == 2 and "key isn't valid" in wrong.stderr
    runs = ana.get(f"{project}/runs").json()
    assert runs[-1]["pipeline"] == "Build server" and runs[-1]["change_id"]


def test_github_addresses(monkeypatch):
    seen = []

    class Reply:
        status_code = 200
        text = LIMIT

        def json(self):
            return {"title": "Raise the limit", "commit": {"message": "Fix it\n\nBody"}}

    def get(self, path, headers):
        seen.append((path, headers["Accept"], self.headers.get("authorization")))
        return Reply()

    monkeypatch.setattr(changes.httpx2.Client, "get", get)
    title, text, url = changes.from_github("https://github.com/bank/app/pull/12/files", None)
    assert (title, text, url) == ("Raise the limit", LIMIT, "https://github.com/bank/app/pull/12")
    assert seen[0] == ("/repos/bank/app/pulls/12", "application/vnd.github.diff", None)
    assert changes.from_github("https://github.com/bank/app/commit/abcdef1", None)[0] == "Fix it"
    changes.from_github("https://github.com/bank/app/compare/main...feature/x", None)
    assert seen[-1][0] == "/repos/bank/app/compare/main...feature/x"
    for bad in ("http://github.com/a/b/pull/1", "https://evil.example/a/b/pull/1", "https://github.com/a/b/pull/x",
                "https://github.com/a/b/compare/../../x...y", "https://github.com/a/b"):  # fmt: skip
        with pytest.raises(PermanentError):
            changes.from_github(bad, None)
