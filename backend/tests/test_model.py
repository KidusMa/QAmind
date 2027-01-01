"""The model path, against a local server that speaks the Anthropic streaming protocol."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app import llm
from app.agents.requirements.schema import Extraction, Review
from app.config import get_settings
from app.errors import PermanentError
from tests.test_text import SPEC

EXTRACTION = {
    "summary": "Customers send money.",
    "actors": [{"name": "Customer", "role": "Sends money.", "quote": ""}],
    "business_rules": [],
    "requirements": [
        {"title": "Daily limit", "statement": "Reject transfers above 5,000 EUR.", "acceptance_criteria": [],
         "quote": "reject transfers above 5,000 EUR per day"},
        {"title": "Invented", "statement": "Send fax.", "acceptance_criteria": [], "quote": "send a fax"},
    ],
}  # fmt: skip
REVIEW = {
    "ambiguities": [], "missing_requirements": [], "risks": [], "improvements": [],
    "missing_criteria": [
        {"requirement_id": "REQ-1", "detail": "No criteria.", "suggested_criteria": ["Given ..."]},
        {"requirement_id": "REQ-99", "detail": "No such requirement.", "suggested_criteria": []},
    ],
    "checklist": [{"task": "Enforce the limit", "requirement_ids": ["REQ-1", "REQ-77"]}],
}  # fmt: skip


@pytest.fixture
def model(monkeypatch):
    """Queue replies as (answer, stop reason) or an HTTP status. Collects the requests that were made."""

    class Fake:
        replies: list = []
        requests: list = []

    fake = Fake()
    fake.replies, fake.requests = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            fake.requests.append(
                {"path": self.path, "beta": self.headers.get("anthropic-beta"), "body": body}
            )
            reply = fake.replies.pop(0)
            if isinstance(reply, int):
                self.send_response(reply)
                self.end_headers()
                return
            answer, stop = reply
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            usage = {"input_tokens": 100, "output_tokens": 1}
            events = [
                {
                    "type": "message_start",
                    "message": {
                        "id": "msg_1",
                        "type": "message",
                        "role": "assistant",
                        "model": body["model"],
                        "content": [],
                        "stop_reason": None,
                        "stop_sequence": None,
                        "usage": usage,
                    },
                },
                {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "text_delta", "text": json.dumps(answer)},
                },
                {"type": "content_block_stop", "index": 0},
                {
                    "type": "message_delta",
                    "delta": {"stop_reason": stop, "stop_sequence": None},
                    "usage": {"input_tokens": 100, "output_tokens": 50},
                },
                {"type": "message_stop"},
            ]
            for event in events:
                self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setenv("QAMIND_LLM_PROVIDER", "anthropic")
    get_settings.cache_clear()
    llm._chat_model.cache_clear()
    yield fake
    server.shutdown()
    monkeypatch.undo()
    get_settings.cache_clear()
    llm._chat_model.cache_clear()


def test_request_shape(model):
    model.replies = [(EXTRACTION, "end_turn")]
    answer, usage = llm.ask(Extraction, "system", "user")
    assert answer.summary == "Customers send money." and usage == {"input_tokens": 100, "output_tokens": 50}
    body = model.requests[0]["body"]
    assert body["model"] == "claude-opus-5-6" and body["stream"] is True
    assert body["thinking"] == {"type": "adaptive"}
    assert body["output_config"]["effort"] == "medium"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in model.requests[0]["beta"]
    assert not {"tool_choice", "tools", "temperature"} & body.keys(), "current Claude models reject these"


def test_unusable_answers(model):
    model.replies = [({}, "schema_enforcement_failed"), (EXTRACTION, "end_turn")]
    assert llm.ask(Extraction, "s", "u")[0].summary
    model.replies = [({"summary": "half"}, "end_turn")] * 2
    with pytest.raises(llm.ModelOutputError):
        llm.ask(Extraction, "s", "u")
    for stop, message in (("refusal", "declined"), ("max_tokens", "too long")):
        model.replies = [({}, stop)]
        with pytest.raises(PermanentError, match=message):
            llm.ask(Review, "s", "u")


def test_analysis_resumes_after_an_outage(model, person, run_jobs):
    ana = person("Ana")
    project = ana.project()
    document = ana.document(project, SPEC)
    run_jobs()
    # The extraction succeeds, then the service is down for the review (the SDK itself makes 3 attempts).
    model.replies = [(EXTRACTION, "end_turn"), 500, 500, 500, (REVIEW, "end_turn")]
    analysis = ana.post(f"{document}/analyses").json()["id"]
    run_jobs()

    done = ana.get(f"{project}/analyses/{analysis}").json()
    assert done["status"] == "ready" and done["engine"] == "claude-opus-5-6"
    assert len(model.requests) == 5, "the finished extraction must not be paid for twice"
    assert [s["name"] for s in done["steps"]] == ["extract", "gather_context", "review", "assemble"]
    items = {i["id"]: i for i in done["result"]["items"]}
    assert items["REQ-1"]["start"] is not None
    assert items["REQ-2"]["start"] is None, "an invented quote must be flagged"
    assert "AC-2" not in items and items["TASK-1"]["refs"] == ["REQ-1"], "unknown ids must be dropped"


def test_ask(model, person, run_jobs):
    ana = person("Ana")
    project = ana.project()
    ana.document(project, SPEC)
    run_jobs()
    model.replies = [({"answer": "5,000 EUR per day.", "passage_numbers": [1, 9]}, "end_turn")]
    reply = ana.post(
        f"{project}/knowledge/ask", json={"question": "What is the daily transfer limit?"}
    ).json()
    assert reply["answer"] == "5,000 EUR per day." and len(reply["passages"]) == 1


def test_the_removed_local_model_means_no_model(monkeypatch):
    """Old .env files say "local". A key that is still in them must not send anything to a provider."""
    monkeypatch.setenv("GOOGLE_API_KEY", "a-key")
    for value, expected in (("local", None), ("none", None), ("google", "gemini-3.8-flash")):
        monkeypatch.setenv("QAMIND_LLM_PROVIDER", value)
        get_settings.cache_clear()
        assert llm.model_name() == expected
    monkeypatch.undo()
    get_settings.cache_clear()
