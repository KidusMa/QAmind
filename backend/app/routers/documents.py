import hashlib
import uuid
from pathlib import PurePath
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import knowledge, storage
from app.config import get_settings
from app.models import Document, DocumentKind, JobStatus
from app.parsing import FILE_TYPES
from app.routers.jobs import enqueue
from app.schemas import ChunkOut, DocumentOut, DocumentText, Name
from app.security import Access, Db, Editor, Viewer
from app.splitting import content
from app.tasks import document_parts, ingest_document

router = APIRouter(prefix="/projects/{project_id}/documents", tags=["documents"])


class PastedText(BaseModel):
    title: Name
    kind: DocumentKind
    text: str = Field(min_length=1)


def find_document(db: Db, access: Access, document_id: uuid.UUID) -> Document:
    document = db.get(Document, document_id)
    if document is None or document.project_id != access.project.id:
        raise HTTPException(404, "Document not found.")
    return document


@router.get("")
def list_documents(access: Viewer, db: Db) -> list[DocumentOut]:
    query = (
        select(Document).where(Document.project_id == access.project.id).order_by(Document.created_at.desc())
    )
    return [DocumentOut.model_validate(d) for d in db.scalars(query)]


@router.post("", status_code=202)
def upload(
    access: Editor, db: Db, file: Annotated[UploadFile, File()], kind: Annotated[DocumentKind, Form()]
) -> DocumentOut:
    limit = get_settings().max_upload_mb
    data = file.file.read(limit * 1024 * 1024 + 1)
    if len(data) > limit * 1024 * 1024:
        raise HTTPException(413, f"This file is larger than {limit} MB.")
    path = PurePath(file.filename or "document")
    file_type = path.suffix.lower().lstrip(".")
    if file_type == "markdown":
        file_type = "md"
    if file_type not in FILE_TYPES:
        raise HTTPException(415, "Upload a PDF, Word (.docx), Markdown, text, JSON or YAML file.")
    return _store(access, db, path.stem[:300] or "Document", kind, file_type, data)


@router.post("/text", status_code=202)
def paste(body: PastedText, access: Editor, db: Db) -> DocumentOut:
    data = body.text.encode()
    if len(data) > get_settings().max_upload_mb * 1024 * 1024:
        raise HTTPException(413, "This text is too long.")
    return _store(access, db, body.title, body.kind, "md", data)


def _store(
    access: Access, db: Db, title: str, kind: DocumentKind, file_type: str, data: bytes
) -> DocumentOut:
    if not data.strip():
        raise HTTPException(422, "This file is empty.")
    document_id = uuid.uuid4()
    document = Document(
        id=document_id,
        project_id=access.project.id,
        title=title,
        kind=kind,
        file_type=file_type,
        size=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        storage_key=f"{access.project.id}/{document_id}.{file_type}",
        created_by=access.user.id,
    )
    db.add(document)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This project already has a document with exactly this content.") from None
    storage.put(document.storage_key, data)
    access.audit(db, "document.added", title)
    db.commit()
    enqueue(db, document, ingest_document)
    return DocumentOut.model_validate(document)


@router.get("/{document_id}")
def get_document(document_id: uuid.UUID, access: Viewer, db: Db) -> DocumentText:
    return DocumentText.model_validate(find_document(db, access, document_id))


@router.get("/{document_id}/chunks")
def list_chunks(document_id: uuid.UUID, access: Viewer, db: Db, text: bool = False) -> list[ChunkOut]:
    """The parts of a long document in order, each with its place in the document. A shorter one has none."""
    document = find_document(db, access, document_id)
    whole = document.text or ""
    return [
        ChunkOut(**p.model_dump(), text=content(p, whole) if text else None) for p in document_parts(document)
    ]


@router.get("/{document_id}/file")
def download(document_id: uuid.UUID, access: Viewer, db: Db) -> Response:
    document = find_document(db, access, document_id)
    name = quote(f"{document.title}.{document.file_type}", safe="")
    return Response(
        storage.get(document.storage_key),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{name}",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/{document_id}/retry", status_code=202)
def retry(document_id: uuid.UUID, access: Editor, db: Db) -> DocumentOut:
    document = find_document(db, access, document_id)
    if document.status != JobStatus.failed:
        raise HTTPException(409, "Only a failed document can be processed again.")
    document.status, document.error = JobStatus.queued, None
    db.commit()
    enqueue(db, document, ingest_document)
    return DocumentOut.model_validate(document)


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: uuid.UUID, access: Editor, db: Db) -> None:
    document = find_document(db, access, document_id)
    access.audit(db, "document.deleted", document.title)
    db.delete(document)
    db.commit()
    knowledge.remove(document.id)
    storage.delete(document.storage_key)
