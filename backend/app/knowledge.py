"""The project knowledge base: chunking, embeddings and vector search."""

import re
import uuid
from dataclasses import dataclass
from functools import lru_cache

from fastembed import TextEmbedding
from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import UnexpectedResponse

from app.config import get_settings


@dataclass
class Chunk:
    start: int
    end: int
    text: str


@dataclass
class Passage:
    document_id: str
    start: int
    end: int
    text: str
    score: float


def split(text: str, size: int, overlap: int) -> list[Chunk]:
    """Split on the best boundary near `size`. Offsets always point into `text`, so results can be highlighted."""
    chunks: list[Chunk] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            for boundary in ("\n\n", "\n", ". ", " "):
                cut = text.rfind(boundary, start + size // 2, end)
                if cut != -1:
                    end = cut + len(boundary)
                    break
        if text[start:end].strip():
            chunks.append(Chunk(start, end, text[start:end]))
        if end == len(text):
            break
        # Step back for overlap, then forward to the start of a word.
        restart = max(end - overlap, start + 1)
        space = text.find(" ", restart, end)
        start = space + 1 if space != -1 else end
    return chunks


@lru_cache
def _embedder() -> TextEmbedding:
    s = get_settings()
    return TextEmbedding(
        s.embedding_model, cache_dir=s.embedding_cache_dir, specific_model_path=s.embedding_model_path
    )


@lru_cache
def _client() -> QdrantClient:
    s = get_settings()
    return QdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key, timeout=30)


def collection(what: str = "passages") -> str:
    """One collection per embedding model, because vectors from different models can't be compared."""
    return f"{what}_" + re.sub(r"[^a-z0-9]+", "_", get_settings().embedding_model.lower())


def _ensure_collection(dimensions: int, name: str) -> None:
    client = _client()
    if client.collection_exists(name):
        return
    try:
        client.create_collection(
            name, vectors_config=models.VectorParams(size=dimensions, distance=models.Distance.COSINE)
        )
    except UnexpectedResponse as exc:
        if exc.status_code != 409:  # another worker created it first
            raise
    client.create_payload_index(
        name, "project_id", models.KeywordIndexParams(type=models.KeywordIndexType.KEYWORD, is_tenant=True)
    )
    client.create_payload_index(name, "document_id", models.PayloadSchemaType.KEYWORD)


def _match(key: str, value: object) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchValue(value=str(value)))


def index(project_id: uuid.UUID, document_id: uuid.UUID, text: str) -> int:
    s = get_settings()
    chunks = split(text, s.chunk_chars, s.chunk_overlap)
    vectors = [v.tolist() for v in _embedder().passage_embed([c.text for c in chunks])]
    _ensure_collection(len(vectors[0]), collection())
    remove(document_id)
    _client().upload_points(
        collection(),
        [
            models.PointStruct(
                id=str(uuid.uuid5(document_id, str(chunk.start))),
                vector=vector,
                payload={
                    "project_id": str(project_id),
                    "document_id": str(document_id),
                    "start": chunk.start,
                    "end": chunk.end,
                    "text": chunk.text,
                },
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ],
        wait=True,
    )
    return len(chunks)


def _remove_where(key: str, value: uuid.UUID) -> None:
    if _client().collection_exists(collection()):
        _client().delete(collection(), models.Filter(must=[_match(key, value)]), wait=True)


def remove(document_id: uuid.UUID) -> None:
    _remove_where("document_id", document_id)


def remove_project(project_id: uuid.UUID) -> None:
    for name in (collection(), collection("issues")):
        if _client().collection_exists(name):
            _client().delete(name, models.Filter(must=[_match("project_id", project_id)]), wait=True)


def search(
    project_id: uuid.UUID, queries: list[str], limit: int = 8, exclude_document: uuid.UUID | None = None
) -> list[Passage]:
    """Best passages across all `queries`, always limited to one project."""
    if not queries or not _client().collection_exists(collection()):
        return []
    where = models.Filter(
        must=[_match("project_id", project_id)],
        must_not=[_match("document_id", exclude_document)] if exclude_document else None,
    )
    responses = _client().query_batch_points(
        collection(),
        [
            models.QueryRequest(query=vector.tolist(), filter=where, limit=limit, with_payload=True)
            for vector in _embedder().query_embed(queries)
        ],
    )
    best: dict[str, Passage] = {}
    for point in (p for r in responses for p in r.points):
        found = best.get(str(point.id))
        if found is None or point.score > found.score:
            payload = {k: v for k, v in (point.payload or {}).items() if k != "project_id"}
            best[str(point.id)] = Passage(**payload, score=point.score)
    return sorted(best.values(), key=lambda p: p.score, reverse=True)[:limit]


def index_issues(project_id: uuid.UUID, texts: dict[uuid.UUID, str]) -> None:
    """Bugs and tracker issues, one vector each, to find duplicates among them."""
    if not texts:
        return
    vectors = [v.tolist() for v in _embedder().passage_embed([t[:4000] for t in texts.values()])]
    _ensure_collection(len(vectors[0]), collection("issues"))
    points = [
        models.PointStruct(id=str(i), vector=v, payload={"project_id": str(project_id)})
        for i, v in zip(texts, vectors, strict=True)
    ]
    _client().upload_points(collection("issues"), points, wait=True)


def remove_issues(ids: list[uuid.UUID]) -> None:
    if ids and _client().collection_exists(collection("issues")):
        _client().delete(collection("issues"), models.PointIdsList(points=[str(i) for i in ids]), wait=True)


def similar_issues(project_id: uuid.UUID, text: str, limit: int = 6) -> list[uuid.UUID]:
    if not _client().collection_exists(collection("issues")):
        return []
    (vector,) = _embedder().query_embed([text[:4000]])
    where = models.Filter(must=[_match("project_id", project_id)])
    found = _client().query_points(
        collection("issues"), query=vector.tolist(), query_filter=where, limit=limit
    )
    return [uuid.UUID(str(p.id)) for p in found.points]


def ping() -> None:
    _client().get_collections()
