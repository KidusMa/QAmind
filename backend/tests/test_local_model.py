"""The local model, against a small server that answers like the `llm` container."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app import llm
from app.agents.requirements.schema import Extraction
from app.config import Settings, get_settings
from app.errors import PermanentError
from tests.test_model import EXTRACTION, REVIEW
from tests.test_text import SPEC


@pytest.fixture
def local(monkeypatch):
    """Queue replies as (answer, finish reason) or (HTTP status, error). `health` holds the next health answers."""

    class Fake:
        replies: list = []
        requests: list = []
        health: list = []

    fake = Fake()
    fake.replies, fake.requests, fake.health = [], [], []

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._send(fake.health.pop(0) if fake.health else 200, {})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            fake.requests.append({"path": self.path, "body": body})
            first, second = fake.replies.pop(0)
            if isinstance(first, int):
                return self._send(first, {"error": second})
            message = {"role": "assistant", "content": first if isinstance(first, str) else json.dumps(first)}
            usage = {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150}
            choice = {"index": 0, "message": message, "finish_reason": second}
            head = {"id": "1", "object": "chat.completion", "created": 1, "model": body["model"]}
            self._send(200, head | {"choices": [choice], "usage": usage})

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("QAMIND_LOCAL_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("QAMIND_LLM_PROVIDER", "local")
    monkeypatch.setattr(llm.time, "sleep", lambda _: None)
    get_settings.cache_clear()
    llm._chat_model.cache_clear()
    yield fake
    server.shutdown()
    monkeypatch.undo()
    get_settings.cache_clear()
    llm._chat_model.cache_clear()


def test_a_key_alone_never_turns_a_cloud_provider_on(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "a-key")
    monkeypatch.setenv("QAMIND_LLM_MODEL", "gemini-3.8-flash")
    for value in ("auto", "local", ""):  # "auto" is in the .env files of earlier versions
        monkeypatch.setenv("QAMIND_LLM_PROVIDER", value)
        get_settings.cache_clear()
        assert Settings().uses_local_model and llm.provider() == "local" and llm.model_name() == "Qwen3.5-4B"
        assert get_settings().analysis_limit == 40_000
    monkeypatch.setenv("QAMIND_LLM_PROVIDER", "google")
    get_settings.cache_clear()
    assert llm.model_name() == "gemini-3.8-flash" and get_settings().analysis_limit == 400_000
    monkeypatch.undo()
    get_settings.cache_clear()


def test_request_shape(local):
    local.replies = [(EXTRACTION, "stop")]
    answer, usage = llm.ask(Extraction, "system", "user", [llm.Picture("Screen 1:", b"png")])
    assert answer.summary == "Customers send money." and usage == {"input_tokens": 100, "output_tokens": 50}
    request = local.requests[0]
    assert request["path"] == "/v1/chat/completions"
    assert request["body"]["response_format"]["type"] == "json_schema"
    system, user = request["body"]["messages"]
    assert "Exact words from the document" in system["content"], "the model must see what each field means"
    kinds = [block["type"] for block in user["content"]]
    assert kinds == ["text", "image_url", "text"]
    assert user["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_problems_are_explained(local):
    too_long = {"code": 400, "type": "exceed_context_size_error",
                "message": "request (40000 tokens) exceeds the available context size (32768 tokens), try increasing it"}  # fmt: skip
    for reply, message in (
        ((400, too_long), "too long for the AI model"),
        (('{"summ', "length"), "too long"),
    ):
        local.replies = [reply]
        with pytest.raises(PermanentError, match=message):
            llm.ask(Extraction, "s", "u")


def test_waits_while_loading_and_says_when_downloading(local, monkeypatch):
    local.health, local.replies = [503, 503], [(EXTRACTION, "stop")]
    assert llm.ask(Extraction, "s", "u")[0].summary
    monkeypatch.setenv("QAMIND_LOCAL_URL", "http://127.0.0.1:9")  # nothing listens during the download
    get_settings.cache_clear()
    with pytest.raises(PermanentError, match="isn't ready yet. The first start downloads it"):
        llm.ask(Extraction, "s", "u")


def test_analysis(local, person, run_jobs):
    ana = person("Ana")
    project = ana.project()
    document = ana.document(project, SPEC)
    run_jobs()
    local.replies = [(EXTRACTION, "stop"), (REVIEW, "stop")]
    analysis = ana.post(f"{document}/analyses").json()["id"]
    run_jobs()
    done = ana.get(f"{project}/analyses/{analysis}").json()
    assert done["status"] == "ready" and done["engine"] == "Qwen3.5-4B"
