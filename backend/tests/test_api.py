import uuid

from sqlalchemy import select

from app.db import new_session
from app.models import User
from app.routers.auth import _user_from_claims
from tests.test_text import SPEC


def test_accounts(person):
    ana = person("Ana")
    assert ana.get("/auth/me").json()["email"] == ana.email
    taken = ana.post(
        "/auth/register", json={"name": "X", "email": ana.email.upper(), "password": "long enough password"}
    )
    assert taken.status_code == 409
    cookie = ana.http.cookies["qamind_session"]
    ana.post("/auth/logout")
    ana.http.cookies.set("qamind_session", cookie)
    assert ana.get("/auth/me").status_code == 401, "signing out must end the session on the server"
    good = {"email": ana.email, "password": "correct horse battery"}
    assert ana.post("/auth/login", json=good).status_code == 200


def test_repeated_wrong_passwords_are_blocked(person):
    ana = person("Ana")
    codes = [
        ana.post("/auth/login", json={"email": ana.email, "password": "wrong"}).status_code for _ in range(11)
    ]
    assert codes == [401] * 10 + [429]


def test_roles(person):
    owner, editor, viewer, stranger = (person(n) for n in ("Olga", "Ed", "Vi", "Sam"))
    project = owner.project()
    for who, role in ((editor, "editor"), (viewer, "viewer")):
        assert owner.post(f"{project}/members", json={"email": who.email, "role": role}).status_code == 201
    text = {"title": "T", "kind": "other", "text": "hello"}

    assert stranger.get(project).status_code == 404
    assert stranger.get(f"{project}/documents").status_code == 404
    assert stranger.post(f"{project}/knowledge/search", json={"question": "hello"}).status_code == 404
    assert viewer.get(f"{project}/documents").status_code == 200
    assert viewer.post(f"{project}/documents/text", json=text).status_code == 403
    assert viewer.get(f"{project}/activity").status_code == 403
    assert editor.post(f"{project}/documents/text", json=text).status_code == 202
    assert (
        editor.post(f"{project}/members", json={"email": stranger.email, "role": "owner"}).status_code == 403
    )
    assert editor.delete(project).status_code == 403


def test_a_project_always_keeps_an_owner(person):
    owner, other = person("Olga"), person("Oz")
    project = owner.project()
    assert owner.delete(f"{project}/members/{owner.id}").status_code == 409
    assert owner.patch(f"{project}/members/{owner.id}", json={"role": "viewer"}).status_code == 409
    owner.post(f"{project}/members", json={"email": other.email, "role": "owner"})
    assert owner.delete(f"{project}/members/{owner.id}").status_code == 204
    assert owner.get(project).status_code == 404


def test_ids_from_another_project_do_not_work(person, run_jobs):
    ana = person("Ana")
    first, second = ana.project("One"), ana.project("Two")
    document = ana.document(first, SPEC)
    run_jobs()
    analysis = ana.post(f"{document}/analyses").json()["id"]
    assert ana.get(document.replace(first, second)).status_code == 404
    assert ana.get(f"{second}/analyses/{analysis}").status_code == 404
    assert ana.get(f"{first}/analyses/{analysis}").status_code == 200


def test_upload_rules(person):
    ana = person("Ana")
    documents = ana.project() + "/documents"

    def send(name, data):
        return ana.post(documents, files={"file": (name, data)}, data={"kind": "requirements"}).status_code

    assert send("a.exe", b"x") == 415
    assert send("a.txt", b"  ") == 422
    assert send("a.txt", b"x" * (20 * 1024 * 1024 + 1)) == 413
    assert send("a.txt", b"fine") == 202
    assert send("copy.txt", b"fine") == 409


def test_document_lifecycle_and_search(person, run_jobs):
    ana, bob = person("Ana"), person("Bob")
    project, other = ana.project(), bob.project()
    document = ana.document(project, SPEC)
    bob.document(other, "Refund rules for transfers above 5,000 EUR per day.")
    bad = ana.post(
        f"{project}/documents", files={"file": ("broken.pdf", b"nope")}, data={"kind": "requirements"}
    ).json()["id"]
    run_jobs()

    ready = ana.get(document).json()
    assert (ready["status"], ready["chunk_count"]) == ("ready", 1)
    failed = ana.get(f"{project}/documents/{bad}").json()
    assert failed["status"] == "failed" and "could not be read" in failed["error"]

    ask = {"question": "transfers above 5,000 EUR per day"}
    found = ana.post(f"{project}/knowledge/search", json=ask).json()
    assert [f["document_title"] for f in found] == ["Spec"], "results must come from this project only"
    assert ready["text"][found[0]["start"] : found[0]["end"]] == found[0]["text"]

    file = ana.get(f"{document}/file")
    assert file.content == SPEC.encode() and "attachment" in file.headers["content-disposition"]

    assert ana.delete(document).status_code == 204
    assert ana.post(f"{project}/knowledge/search", json=ask).json() == []


def test_analysis(person, run_jobs):
    ana = person("Ana")
    project = ana.project()
    ana.document(
        project, "The system must reject transfers above 5,000 EUR per day, except for staff.", title="Policy"
    )
    document = ana.document(project, SPEC)
    run_jobs()
    started = ana.post(f"{document}/analyses")
    assert started.status_code == 202
    run_jobs()

    done = ana.get(f"{project}/analyses/{started.json()['id']}").json()
    assert done["status"] == "ready" and done["engine"] == "rules"
    assert [s["name"] for s in done["steps"]] == ["extract", "gather_context", "review", "assemble"]
    assert {s["status"] for s in done["steps"]} == {"ready"}
    assert [s["title"] for s in done["result"]["sources"]] == ["Policy"]

    exported = ana.get(f"{project}/analyses/{done['id']}/export.md").text
    assert "fixed rules, no AI model" in exported and "- [ ] Implement and verify" in exported
    actions = [e["action"] for e in ana.get(f"{project}/activity").json()]
    assert actions == ["analysis.started", "document.added", "document.added", "project.created"]


def test_only_one_analysis_at_a_time(person, run_jobs):
    ana = person("Ana")
    document = ana.document(ana.project(), SPEC)
    assert ana.post(f"{document}/analyses").status_code == 409, "not processed yet"
    run_jobs()
    from app.tasks import analyze_requirements

    analyze_requirements.send = lambda *_: None  # keep it queued
    try:
        assert ana.post(f"{document}/analyses").status_code == 202
        assert ana.post(f"{document}/analyses").status_code == 409
    finally:
        del analyze_requirements.send


def test_single_sign_on_takes_over_an_unproven_password_account(person):
    ana = person("Ana")
    claims = {"iss": "https://idp", "sub": uuid.uuid4().hex, "email": ana.email, "email_verified": False}
    with new_session() as db:
        assert _user_from_claims(db, claims) is None, "an unverified email must not match an account"
        assert str(_user_from_claims(db, claims | {"email_verified": True}).id) == ana.id
        db.commit()
        assert db.scalar(select(User).where(User.email == ana.email)).password_hash is None
        assert _user_from_claims(db, claims | {"email_verified": True, "sub": "someone-else"}) is None
    assert ana.get("/auth/me").status_code == 401
