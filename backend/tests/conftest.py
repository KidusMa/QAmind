"""API tests run against the real services from compose.yaml, in a separate database, bucket and collection.

Start them with `docker compose up -d --wait postgres redis rabbitmq qdrant storage`.
"""

import hashlib
import os
import re
import uuid

import pytest

BASE = "postgresql+psycopg://qamind:qamind@localhost:5432"
os.environ |= {
    "QAMIND_SECRET_KEY": "test-secret-key-that-is-long-enough-000",
    "QAMIND_PUBLIC_URL": "http://testserver",
    "QAMIND_DATABASE_URL": f"{BASE}/qamind_test",
    "QAMIND_REDIS_URL": "redis://localhost:6379/15",
    "QAMIND_S3_BUCKET": "qamind-test",
    "QAMIND_EMBEDDING_MODEL": "test-words",
    "QAMIND_LLM_PROVIDER": "none",
    "QAMIND_LLM_MODEL": "",
    "QAMIND_ALLOW_SIGNUP": "true",
}

import dramatiq  # noqa: E402
from dramatiq.brokers.stub import StubBroker  # noqa: E402

import app.queue  # noqa: E402

app.queue.broker = StubBroker()
dramatiq.set_broker(app.queue.broker)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from app import knowledge  # noqa: E402
from app.main import app as api  # noqa: E402
from app.security import get_redis  # noqa: E402


class WordEmbedder:
    """Counts words into 256 buckets. Texts that share words are similar, which is all these tests need."""

    def _embed(self, texts):
        import numpy as np

        for t in texts:
            vector = np.zeros(256)
            for word in re.findall(r"\w+", t.lower()):
                vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 256] += 1
            yield vector / (np.linalg.norm(vector) or 1)

    passage_embed = query_embed = _embed


@pytest.fixture(scope="session")
def database():
    admin = create_engine(f"{BASE}/qamind", isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text("drop database if exists qamind_test with (force)"))
        connection.execute(text("create database qamind_test"))
    from app.cli import migrate

    migrate()
    get_redis().flushdb()


@pytest.fixture(autouse=True)
def embedder(monkeypatch):
    monkeypatch.setattr(knowledge, "_embedder", lambda: WordEmbedder())


@pytest.fixture
def run_jobs(database):
    broker = app.queue.broker
    broker.flush_all()
    worker = dramatiq.Worker(broker, worker_timeout=50, worker_threads=2)
    worker.start()

    def wait():
        broker.join("default", timeout=60_000)
        worker.join()

    yield wait
    broker.join("default", timeout=60_000, fail_fast=False)  # stopping mid-job would lose the message
    worker.stop()


class Person:
    def __init__(self, name: str):
        self.email = f"{name.lower()}-{uuid.uuid4().hex[:8]}@example.com"
        self.http = TestClient(api, raise_server_exceptions=False)
        reply = self.http.post(
            "/api/auth/register",
            json={"name": name, "email": self.email, "password": "correct horse battery"},
        )
        assert reply.status_code == 201, reply.text
        self.id = reply.json()["id"]

    def __getattr__(self, verb):
        def call(path, **kwargs):
            return self.http.request(verb.upper(), "/api" + path, **kwargs)

        return call

    def project(self, name="Payments"):
        return "/projects/" + self.post("/projects", json={"name": name}).json()["id"]

    def document(self, project, body, title="Spec", kind="requirements"):
        reply = self.post(f"{project}/documents/text", json={"title": title, "kind": kind, "text": body})
        assert reply.status_code == 202, reply.text
        return f"{project}/documents/{reply.json()['id']}"


@pytest.fixture
def person(database):
    return Person
