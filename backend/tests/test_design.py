"""The design agent: measured checks, tokens, Figma import and reviews, with stand-ins for Figma and the models."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from app import figma, llm
from app.agents.design import color, tokens
from app.agents.design.measure import measure
from app.agents.design.schema import Conclusion, Item, Look, Section
from app.agents.design.score import score
from app.agents.design.snapshot import from_figma
from app.config import get_settings
from app.errors import PermanentError
from tests.test_model import model  # noqa: F401  (a fixture)
from tests.test_text import SPEC

SAMPLE = Path(__file__).parents[2] / "samples" / "send-money-design"
FILE = json.loads((SAMPLE / "send-money.json").read_text(encoding="utf-8"))
PICTURES = sorted(SAMPLE.glob("*.png"))
TOKEN = "figd_a-token-for-tests"


def sample():
    return from_figma([FILE["document"]], FILE["components"], FILE["componentSets"])


def frame(*children, width=390, fill="#ffffff", **extra):
    return node("FRAME", "Screen", 0, 0, width, 800, fill, children=list(children), **extra)


def node(kind, name, x, y, w, h, fill=None, **extra):
    r, g, b = (int((fill or "#000000")[i : i + 2], 16) / 255 for i in (1, 3, 5))
    return {
        "id": f"{name}-{x}-{y}", "name": name, "type": kind,
        "absoluteBoundingBox": {"x": x, "y": y, "width": w, "height": h},
        "fills": [{"type": "SOLID", "color": {"r": r, "g": g, "b": b, "a": 1}}] if fill else [],
    } | extra  # fmt: skip


def text(value, fill, size=16, **extra):
    return node("TEXT", value, 20, 20, 200, 24, fill, characters=value, style={"fontSize": size}, **extra)


def titles(*children, **extra):
    return [i.title for i in measure(from_figma([frame(*children, **extra)], {}, {}), None)[0]]


def test_color():
    assert color.contrast("#000000", "#ffffff") == pytest.approx(21)
    assert color.contrast("#767676", "#ffffff") == pytest.approx(4.54, abs=0.01)
    assert color.contrast("#777777", "#ffffff") < 4.5
    assert color.parse("rgb(10, 84, 104)") == color.parse("#0a5468ff") == "#0a5468"
    assert color.difference("#0a5468", "#0b566b") < 2.5 < color.difference("#0a5468", "#51626c")


def test_contrast_uses_what_is_really_behind_the_text():
    assert "Text contrast is 4.47:1, below 4.5:1" in titles(text("Hi", "#777777"))
    assert titles(text("Hi", "#777777", size=24)) == [], "large text needs 3:1"
    # Black at 40% on white is a light grey, and so is a half-transparent parent's text.
    assert any("contrast" in t for t in titles(text("Hi", "#000000", opacity=0.4)))
    dark = node("RECTANGLE", "Card", 0, 0, 390, 200, "#111111")
    assert titles(dark, text("Hi", "#ffffff")) == []
    assert any("contrast" in t for t in titles(dark, text("Hi", "#222222")))
    assert titles(node("FRAME", "Button disabled", 0, 0, 300, 60, children=[text("Hi", "#dddddd")])) == [
        "No keyboard focus style is shown"
    ], "inactive controls are exempt"
    assert titles(text("Hidden", "#fefefe", visible=False)) == []

    photo = node("RECTANGLE", "Photo", 0, 0, 390, 200) | {"fills": [{"type": "IMAGE"}]}
    items, notes, _ = measure(from_figma([frame(photo, text("Hi", "#eeeeee"))], {}, {}), None)
    assert items == [] and "1 of 1 texts could not be measured" in notes[0]


def test_sample_design():
    items, _, counts = measure(sample(), None)
    found = {i.title: i for i in items}
    assert counts["texts"] == 35
    assert found["Text contrast is 2.44:1, below 4.5:1"].place_count == 5
    assert found["Controls are smaller than 24 × 24 px"].places[0].screen == 3
    assert "#0b566b is almost the same as #0a5468" in found
    assert [p.label for p in found["Copies are not linked to their component"].places] == ["Button copy"]
    assert all(0 <= v <= 1 for i in items for p in i.places if p.box for v in p.box)

    system = tokens.parse((SAMPLE / "design-tokens.json").read_bytes())
    assert system.colors["color/primary"] == "#0a5468" and system.spacing == [4, 8, 12, 16, 24]
    assert system.families == ["IBM Plex Sans"] and system.radii == [8]
    against = {i.title: i for i in measure(sample(), system)[0]}
    assert against["#0b566b is not in the design system"].suggestion == "Use color/primary."
    assert "#0a5468 is not in the design system" not in against


def test_token_formats():
    studio = {"global": {"blue": {"value": "#00f", "type": "color"}, "gap": {"value": "8", "type": "spacing"}},
              "theme": {"accent": {"value": "{blue}", "type": "color"}, "loop": {"value": "{theme.loop}"}}}  # fmt: skip
    found = tokens.parse(json.dumps(studio).encode())
    assert found.colors["theme/accent"] == "#0000ff" and found.spacing == [8]
    modern = {"c": {"$type": "color", "a": {"$value": {"colorSpace": "srgb", "components": [1, 0, 0]}}},
              "text": {"$type": "typography", "body": {"$value": {"fontFamily": "Inter", "fontSize": "1rem"}}}}  # fmt: skip
    found = tokens.parse(json.dumps(modern).encode())
    assert found.colors == {"c/a": "#ff0000"} and found.font_sizes == [16] and found.families == ["Inter"]
    for bad in (b"not json", b"{}", b"[]", b'{"a": 1}'):
        with pytest.raises(PermanentError):
            tokens.parse(bad)


def test_score():
    def total(*severities):
        return score([Item(section=Section.accessibility, title="x", severity=s) for s in severities], set())

    assert (total().total, total().verdict) == (100, "ready")
    assert (total("high").total, total("high").verdict) == (93, "needs_work"), "a blocker is never ready"
    assert total(*["high"] * 9).categories[0].score == 0
    assert score([], {Section.layout}).categories[-1].score is None


def test_figma_links():
    link = figma.parse_link("https://www.figma.com/design/AbC123/Send-money?node-id=12-345&t=x")
    assert (link.key, link.node) == ("AbC123", "12:345")
    assert figma.parse_link("https://figma.com/file/AbC123").node is None
    assert figma.parse_link("https://www.figma.com/design/AbC/branch/XyZ/Name").key == "XyZ"
    for bad in ("https://evil.com/design/AbC123/x", "http://www.figma.com/design/A/x", "https://figma.com.evil.com/file/A",
                "https://www.figma.com/board/AbC/x", "hello"):  # fmt: skip
        with pytest.raises(PermanentError):
            figma.parse_link(bad)


@pytest.fixture
def figma_api(monkeypatch):
    """Answers like Figma for one file. `fail` holds (status, headers) for the next requests."""

    class Fake:
        fail: list = []
        requests: list = []

    fake = Fake()
    fake.fail, fake.requests = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path.split("?")[0]
            fake.requests.append((self.path, self.headers.get("X-Figma-Token")))
            if fake.fail:
                status, headers = fake.fail.pop(0)
                return self.reply(status, b"{}", headers)
            if path.startswith("/picture/"):
                return self.reply(200, PICTURES[int(path.split("/")[-1])].read_bytes())
            screens = FILE["document"]["children"][0]["children"][:5]
            if path == "/v1/images/KEY":
                base = f"http://127.0.0.1:{self.server.server_port}/picture/"
                body = {"images": {s["id"]: f"{base}{n}" for n, s in enumerate(screens)}}
                body["images"][screens[4]["id"]] = None
            elif path == "/v1/files/KEY/nodes":
                body = {"nodes": {"0:1": {k: FILE[k] for k in ("components", "componentSets")}}}
                body["nodes"]["0:1"]["document"] = FILE["document"]["children"][0]
            else:
                body = FILE
            self.reply(200, json.dumps(body).encode())

        def reply(self, status, body, headers=None):
            self.send_response(status)
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(get_settings(), "figma_api_url", f"http://127.0.0.1:{server.server_port}")
    yield fake
    server.shutdown()


def add_sample(who, project, *files):
    chosen = [("files", (f.name, f.read_bytes())) for f in files]
    return who.post(f"{project}/designs", data={"title": "Send money"}, files=chosen)


def test_review_without_a_model(person, run_jobs):
    ana = person("Ana")
    project = ana.project()
    ana.document(project, SPEC)
    run_jobs()
    added = add_sample(ana, project, SAMPLE / "send-money.json", *PICTURES)
    assert added.status_code == 201 and added.json()["screen_count"] == 5, added.text
    design = f"{project}/designs/{added.json()['id']}"
    review = ana.post(f"{design}/reviews")
    assert review.status_code == 202
    run_jobs()

    done = ana.get(f"{project}/reviews/{review.json()['id']}").json()
    assert done["status"] == "ready", done
    assert [s["name"] for s in done["steps"]] == ["measure", "gather_context", "look", "conclude", "assemble"]
    result = done["result"]
    states = {s["state"]: s["status"] for s in result["states"]}
    assert states["success"] == "shown" and states["error"] == "missing"
    assert result["score"]["verdict"] == "not_ready"
    assert {"section": "layout", "score": None} in result["score"]["categories"]
    ids = [i["id"] for i in result["items"]]
    assert len(ids) == len(set(ids)) and {"A11Y-1", "GAP-1", "TEST-1", "TASK-1"} <= set(ids)

    picture = ana.get(f"{design}/images/{result['screens'][0]['image']}")
    assert picture.headers["content-type"] == "image/png" and picture.content == PICTURES[0].read_bytes()
    assert ana.get(f"{design}/images/1/40").status_code == 404
    exported = ana.get(f"{project}/reviews/{done['id']}/export.md").text
    assert "# Design review: Send money" in exported and "2.44:1" in exported
    listed = ana.get(f"{project}/designs").json()[0]
    assert (listed["score"], listed["verdict"]) == (result["score"]["total"], "not_ready")
    assert ana.get(f"{project}/analyses").json() == [], "design reviews are not document analyses"
    assert ana.get(f"{project}/analyses/{done['id']}").status_code == 404

    assert ana.delete(design).status_code == 204
    assert ana.get(f"{design}/images/1/1").status_code == 404
    assert ana.get(f"{project}/reviews/{done['id']}").status_code == 404


def test_design_uploads_are_checked(person):
    ana = person("Ana")
    project = ana.project()
    designs = f"{project}/designs"

    def send(*files):
        return ana.post(designs, data={"title": "T"}, files=[("files", f) for f in files])

    assert "could not be read" in send(("a.png", b"nope")).json()["detail"]
    assert "not a Figma file" in send(("a.json", b'{"document": 3}')).json()["detail"]
    assert "not a Figma file" in send(("a.json", b"[]")).json()["detail"]
    assert "No screens" in send(("a.json", b'{"document": {"type": "DOCUMENT"}}')).json()["detail"]
    picture = PICTURES[0].read_bytes()
    assert send(("a.png", picture), ("a.jpg", picture)).status_code == 422
    many = send(("10 Done.png", picture), ("2 Amount.png", picture))
    assert many.status_code == 201 and many.json()["source"] == "images"
    design = f"{designs}/{many.json()['id']}"
    assert [s["name"] for s in ana.get(f"{design}/screens").json()] == ["2 Amount", "10 Done"]
    refused = ana.post(f"{design}/reviews")
    assert refused.status_code == 409 and "needs an AI model" in refused.json()["detail"]


def test_design_access(person):
    owner, editor, viewer, stranger = (person(n) for n in ("Olga", "Ed", "Vi", "Sam"))
    project = owner.project()
    for who, role in ((editor, "editor"), (viewer, "viewer")):
        owner.post(f"{project}/members", json={"email": who.email, "role": role})
    design = f"{project}/designs/{add_sample(editor, project, SAMPLE / 'send-money.json').json()['id']}"
    assert viewer.get(design).status_code == 200
    assert add_sample(viewer, project, PICTURES[0]).status_code == 403
    assert viewer.post(f"{design}/reviews").status_code == 403
    assert viewer.delete(design).status_code == 403
    assert editor.put(f"{project}/figma-token", json={"token": TOKEN}).status_code == 403
    for path in (design, f"{design}/screens", f"{design}/images/1/1", f"{design}/reviews"):
        assert stranger.get(path).status_code == 404
        assert stranger.get(path.replace(project, stranger.project())).status_code == 404


def test_figma_import(person, run_jobs, figma_api):
    ana = person("Ana")
    project = ana.project()
    body = {"title": "Send money", "url": "https://www.figma.com/design/KEY/Send-money"}
    assert ana.post(f"{project}/designs/figma", json=body).status_code == 409, "no token yet"
    assert ana.put(f"{project}/figma-token", json={"token": TOKEN}).status_code == 204
    options = ana.get(f"{project}/design-options")
    assert options.json()["figma_connected"] and TOKEN not in options.text
    assert ana.post(f"{project}/designs/figma", json=body | {"url": "https://x.com"}).status_code == 422

    design = f"{project}/designs/{ana.post(f'{project}/designs/figma', json=body).json()['id']}"
    run_jobs()
    found = ana.get(design).json()
    assert (found["status"], found["screen_count"], found["error"]) == ("ready", 5, None)
    assert [p.split("?")[0] for p, _ in figma_api.requests[:3]] == [
        "/v1/files/KEY",
        "/v1/files/KEY/nodes",
        "/v1/images/KEY",
    ]
    assert {t for p, t in figma_api.requests if p.startswith("/v1")} == {TOKEN}
    assert {t for p, t in figma_api.requests if p.startswith("/picture")} == {None}, "not sent to file hosts"
    assert ana.get(f"{design}/screens").json()[4]["image"] is None, "Figma could not draw this one"

    figma_api.fail = [(429, {"retry-after": "172000"})]
    assert ana.post(f"{design}/refresh").status_code == 202
    run_jobs()
    found = ana.get(design).json()
    assert found["status"] == "ready" and found["error"].endswith("Try again in 2 days.")
    ana.post(f"{design}/refresh")
    run_jobs()
    found = ana.get(design).json()
    assert (found["imports"], found["error"]) == (2, None)

    figma_api.fail = [(403, {})]
    other = ana.post(f"{project}/designs/figma", json=body).json()["id"]
    run_jobs()
    failed = ana.get(f"{project}/designs/{other}").json()
    assert failed["status"] == "failed" and "refused the access token" in failed["error"]


LOOK = {
    "screens": [{"screen": 1, "purpose": "Pick a payee.", "states": ["empty"]}, {"screen": 9, "purpose": "", "states": []}],
    "observations": [
        {"area": "layout", "title": "Fee is easy to miss", "problem": "p", "fix": "f", "standard": "", "severity": "medium",
         "spots": [{"screen": 1, "layer_id": "", "left": 100, "top": 200, "right": 300, "bottom": 250},
                   {"screen": 1, "layer_id": "made:up", "left": 0, "top": 0, "right": 0, "bottom": 0},
                   {"screen": 77, "layer_id": "", "left": 0, "top": 0, "right": 9, "bottom": 9}]},
    ],
}  # fmt: skip
CONCLUSION = {
    "summary": "Payments flow.",
    "missing_states": [{"state": "error", "title": "No error state", "reason": "r", "design": "d", "severity": "high", "screens": [2, 50]}],
    "missing_parts": [{"title": "Fee details", "reason": "r", "severity": "low", "screens": []}],
    "test_cases": [{"title": "Send money", "category": "functional", "preconditions": [], "steps": ["Tap"], "expected": "Sent", "screens": [1]}],
    "checklist": [{"task": "Build it", "screens": []}],
}  # fmt: skip


def test_review_of_pictures_with_a_model(model, person, run_jobs):  # noqa: F811
    ana = person("Ana")
    project = ana.project()
    design = f"{project}/designs/{add_sample(ana, project, *PICTURES).json()['id']}"
    model.replies = [(LOOK, "end_turn"), 500, 500, 500, (CONCLUSION, "end_turn")]
    review = ana.post(f"{design}/reviews").json()["id"]
    run_jobs()
    done = ana.get(f"{project}/reviews/{review}").json()
    assert done["status"] == "ready", done
    assert len(model.requests) == 5, "the pictures must not be paid for twice"

    content = model.requests[0]["body"]["messages"][0]["content"]
    assert [b["type"] for b in content] == ["text", "image"] * 5 + ["text"]
    assert content[1]["source"]["media_type"] == "image/png"

    items = {i["id"]: i for i in done["result"]["items"]}
    box, whole = items["LAY-1"]["places"]
    assert box["approximate"] and box["box"] == pytest.approx([0.1, 0.2, 0.2, 0.05])
    assert whole["box"] is None, "a made-up layer id must not be trusted"
    assert [p["screen"] for p in items["GAP-1"]["places"]] == [2]
    states = {s["state"]: s["status"] for s in done["result"]["states"]}
    assert (states["empty"], states["error"], states["offline"]) == ("shown", "missing", "not_needed")


def test_gemini(monkeypatch):
    """The request and the answers as Google's API has them."""
    requests, replies = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append((self.path, json.loads(self.rfile.read(int(self.headers["content-length"])))))
            status, body = replies.pop(0)
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("GOOGLE_API_KEY", "test")
    monkeypatch.setenv("QAMIND_LLM_PROVIDER", "google")
    get_settings.cache_clear()
    llm._chat_model.cache_clear()

    def answer(value, stop="STOP"):
        part = {"content": {"role": "model", "parts": [{"text": json.dumps(value)}]}, "finishReason": stop}
        return 200, {
            "candidates": [part],
            "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 3},
        }

    def error(code, status, message):
        return code, {"error": {"code": code, "status": status, "message": message}}

    try:
        replies[:] = [answer(LOOK), answer(CONCLUSION)]
        picture = llm.Picture("Screen 1", PICTURES[0].read_bytes())
        look, usage = llm.ask(Look, "system", "user", [picture])
        assert look.screens[0].states == ["empty"] and usage["input_tokens"] == 7
        path, body = requests[0]
        assert "gemini-3.8-flash" in path, "a Google key alone must be enough"
        parts = body["contents"][0]["parts"]
        assert parts[1]["inlineData"]["mime_type"] == "image/png"
        assert body["generationConfig"]["responseMimeType"] == "application/json"
        assert llm.ask(Conclusion, "s", "u")[0].summary == "Payments flow."

        for reply, message in (
            (
                error(400, "INVALID_ARGUMENT", "API key not valid. Please pass a valid API key."),
                "key was refused",
            ),
            (error(403, "PERMISSION_DENIED", "Denied"), "key was refused"),
            (error(404, "NOT_FOUND", "models/x is not found"), "no model called"),
            (answer({}, "MAX_TOKENS"), "too long"),
            (answer({}, "SAFETY"), "declined"),
        ):
            replies[:] = [reply]
            with pytest.raises(PermanentError, match=message):
                llm.ask(Look, "s", "u")
    finally:
        server.shutdown()
        monkeypatch.undo()
        get_settings.cache_clear()
        llm._chat_model.cache_clear()
