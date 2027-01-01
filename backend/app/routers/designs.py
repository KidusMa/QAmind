import io
import json
import re
import uuid
from pathlib import PurePath
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from PIL import Image  # installed with fastembed
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import defer

from app import figma, llm, storage
from app.agents.design import snapshot as snapshots
from app.agents.design import tokens as token_files
from app.agents.design.engines import RULES_ENGINE
from app.agents.design.export import to_markdown
from app.agents.design.schema import DesignReport
from app.agents.design.snapshot import Screen, Snapshot
from app.config import get_settings
from app.errors import PermanentError
from app.models import Agent, Analysis, Design, DesignSettings, DesignSource, JobStatus
from app.routers.jobs import enqueue
from app.schemas import DesignListed, DesignOptions, DesignOut, Name, ReviewOut, ReviewSummary
from app.security import Access, Db, Editor, Owner, Viewer, encrypt
from app.tasks import import_design, review_design, save_design

router = APIRouter(prefix="/projects/{project_id}", tags=["designs"])

_ACTIVE = [JobStatus.queued, JobStatus.running]
_IMAGE_TYPES = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}
_MAX_PIXELS = 50_000_000


class FigmaLink(BaseModel):
    title: Name
    url: str = Field(max_length=2000)


class FigmaToken(BaseModel):
    token: str = Field(min_length=10, max_length=500)


def _find(db: Db, access: Access, design_id: uuid.UUID) -> Design:
    design = db.get(Design, design_id)
    if design is None or design.project_id != access.project.id:
        raise HTTPException(404, "Design not found.")
    return design


def _being_reviewed(db: Db, design: Design) -> bool:
    query = select(Analysis.id).where(
        Analysis.design_id == design.id, Analysis.agent == Agent.design_review, Analysis.status.in_(_ACTIVE)
    )
    return db.scalar(query.limit(1)) is not None


def _find_review(db: Db, access: Access, review_id: uuid.UUID) -> Analysis:
    review = db.get(Analysis, review_id)
    if review is None or review.project_id != access.project.id or review.agent != Agent.design_review:
        raise HTTPException(404, "Review not found.")
    return review


# --- Settings ---------------------------------------------------------------------------------------------


@router.get("/design-options")
def options(access: Viewer, db: Db) -> DesignOptions:
    found = db.get(DesignSettings, access.project.id)
    tokens = token_files.Tokens(**found.tokens) if found and found.tokens else None
    return DesignOptions(
        ai_model=llm.model_name() is not None,
        figma_connected=bool(found and found.figma_token),
        tokens_name=found.tokens_name if found else None,
        tokens_count=tokens.count if tokens else 0,
    )


def _settings(db: Db, access: Access) -> DesignSettings:
    found = db.get(DesignSettings, access.project.id)
    if found is None:
        found = DesignSettings(project_id=access.project.id)
        db.add(found)
    return found


@router.put("/figma-token", status_code=204)
def set_figma_token(body: FigmaToken, access: Owner, db: Db) -> None:
    """The token is stored encrypted and never sent back."""
    _settings(db, access).figma_token = encrypt(body.token.strip())
    access.audit(db, "figma.connected")
    db.commit()


@router.delete("/figma-token", status_code=204)
def remove_figma_token(access: Owner, db: Db) -> None:
    _settings(db, access).figma_token = None
    access.audit(db, "figma.disconnected")
    db.commit()


@router.put("/design-tokens", status_code=204)
def set_design_tokens(access: Editor, db: Db, file: Annotated[UploadFile, File()]) -> None:
    try:
        tokens = token_files.parse(_read(file))
    except PermanentError as exc:
        raise HTTPException(422, str(exc)) from None
    found = _settings(db, access)
    found.tokens, found.tokens_name = tokens.model_dump(), (file.filename or "tokens.json")[:300]
    access.audit(db, "design_system.updated", found.tokens_name)
    db.commit()


@router.delete("/design-tokens", status_code=204)
def remove_design_tokens(access: Editor, db: Db) -> None:
    found = _settings(db, access)
    found.tokens = found.tokens_name = None
    access.audit(db, "design_system.removed")
    db.commit()


# --- Designs ----------------------------------------------------------------------------------------------


@router.get("/designs")
def list_designs(access: Viewer, db: Db) -> list[DesignListed]:
    designs = db.scalars(
        select(Design).where(Design.project_id == access.project.id).order_by(Design.created_at.desc())
    ).all()
    total, verdict = (Analysis.result["score"][k].astext for k in ("total", "verdict"))
    latest = {
        row.design_id: row
        for row in db.execute(
            select(Analysis.design_id, total.label("total"), verdict.label("verdict"))
            .where(Analysis.project_id == access.project.id, Analysis.agent == Agent.design_review)
            .where(Analysis.status == JobStatus.ready)
            .ext(distinct_on(Analysis.design_id))
            .order_by(Analysis.design_id, Analysis.created_at.desc())
        )
    }
    result = []
    for design in designs:
        out = DesignListed.model_validate(design)
        if row := latest.get(design.id):
            out.score, out.verdict = int(row.total), row.verdict
        result.append(out)
    return result


@router.post("/designs/figma", status_code=202)
def add_from_figma(body: FigmaLink, access: Editor, db: Db) -> DesignOut:
    try:
        figma.parse_link(body.url)
    except PermanentError as exc:
        raise HTTPException(422, str(exc)) from None
    settings = db.get(DesignSettings, access.project.id)
    if settings is None or settings.figma_token is None:
        raise HTTPException(409, "Connect Figma first. An owner of this project can add an access token.")
    design = Design(
        project_id=access.project.id,
        title=body.title,
        source=DesignSource.figma,
        figma_url=body.url.strip(),
        created_by=access.user.id,
    )
    db.add(design)
    access.audit(db, "design.added", design.title)
    db.commit()
    enqueue(db, design, import_design)
    return DesignOut.model_validate(design)


@router.post("/designs", status_code=201)
def upload(
    access: Editor, db: Db, title: Annotated[Name, Form()], files: Annotated[list[UploadFile], File()]
) -> DesignOut:
    """Pictures of screens, or the JSON of a Figma file with pictures named after its frames."""
    try:
        found, pictures, source = _read_files(files)
    except PermanentError as exc:
        raise HTTPException(422, str(exc)) from None
    design = Design(
        id=uuid.uuid4(),
        project_id=access.project.id,
        title=title,
        source=source,
        imports=0,
        created_by=access.user.id,
    )
    for name, value in save_design(design, found, pictures).items():
        setattr(design, name, value)
    db.add(design)
    access.audit(db, "design.added", title)
    db.commit()
    return DesignOut.model_validate(design)


def _read(file: UploadFile) -> bytes:
    limit = get_settings().max_upload_mb
    data = file.file.read(limit * 1024 * 1024 + 1)
    if len(data) > limit * 1024 * 1024:
        raise HTTPException(413, f"{file.filename} is larger than {limit} MB.")
    return data


def _read_files(files: list[UploadFile]) -> tuple[Snapshot, list[bytes | None], DesignSource]:
    tree: dict | None = None
    pictures: dict[str, tuple[bytes, int, int]] = {}
    if len(files) > snapshots.MAX_SCREENS + 1:
        raise PermanentError(f"A design can have at most {snapshots.MAX_SCREENS} screens.")
    for file in sorted(files, key=lambda f: _natural(f.filename or "")):
        path = PurePath(file.filename or "Screen")
        data = _read(file)
        if path.suffix.lower() == ".json":
            if tree is not None:
                raise PermanentError("Add one Figma JSON file at a time.")
            try:
                tree = json.loads(data)
            except ValueError:
                raise PermanentError(f"{path.name} is not valid JSON.") from None
        elif path.stem in pictures:
            raise PermanentError(f"Two pictures are called {path.stem}. Give each screen its own name.")
        else:
            pictures[path.stem] = (data, *_picture_size(path.name, data))
    if tree is None:
        snapshots.check_count(len(pictures))
        screens = [
            Screen(id=name[:200], name=name[:200], width=w, height=h) for name, (_, w, h) in pictures.items()
        ]
        return Snapshot(screens=screens), [p[0] for p in pictures.values()], DesignSource.images
    try:
        parts = [n for n in tree["nodes"].values() if n] if "nodes" in tree else [tree]
        found = snapshots.from_figma(
            [p["document"] for p in parts],
            {k: v for p in parts for k, v in (p.get("components") or {}).items()},
            {k: v for p in parts for k, v in (p.get("componentSets") or {}).items()},
        )
    except (KeyError, TypeError, AttributeError, ValueError, RecursionError):
        raise PermanentError(
            "This JSON is not a Figma file. It should be what Figma's API returns for a file."
        ) from None
    return (
        found,
        [pictures[s.name][0] if s.name in pictures else None for s in found.screens],
        DesignSource.file,
    )


def _natural(name: str) -> list[tuple[int, str]]:
    """So that “10 Done” comes after “2 Amount”."""
    return [(int(p), "") if p.isdigit() else (-1, p.lower()) for p in re.split(r"(\d+)", name) if p]


def _picture_size(name: str, data: bytes) -> tuple[int, int]:
    try:
        with Image.open(io.BytesIO(data), formats=list(_IMAGE_TYPES)) as image:
            if image.width * image.height > _MAX_PIXELS:
                raise PermanentError(f"{name} has too many pixels. Export it at a smaller scale.")
            size = image.size
            image.load()
            return size
    except PermanentError:
        raise
    except Exception:
        raise PermanentError(f"{name} could not be read. Add PNG, JPEG or WebP pictures.") from None


@router.get("/designs/{design_id}")
def get_design(design_id: uuid.UUID, access: Viewer, db: Db) -> DesignOut:
    return DesignOut.model_validate(_find(db, access, design_id))


@router.get("/designs/{design_id}/screens")
def list_screens(design_id: uuid.UUID, access: Viewer, db: Db) -> list[dict]:
    """The screens of the latest import, for a design that has no review yet."""
    design = _find(db, access, design_id)
    if not design.imports:
        return []
    found = Snapshot.model_validate_json(storage.get(f"{design.folder}{design.imports}/snapshot.json"))
    return [
        {"number": n, **s.model_dump(include={"name", "page", "width", "height", "image"}), "purpose": ""}
        for n, s in enumerate(found.screens, 1)
    ]


@router.get("/designs/{design_id}/images/{number}/{screen}")
def get_image(design_id: uuid.UUID, number: int, screen: int, access: Viewer, db: Db) -> Response:
    design = _find(db, access, design_id)
    if not (1 <= number <= design.imports and 1 <= screen <= snapshots.MAX_SCREENS):
        raise HTTPException(404, "Picture not found.")
    try:
        data = storage.get(f"{design.folder}{number}/{screen}")
    except storage.NotFound:
        raise HTTPException(404, "Picture not found.") from None
    with Image.open(io.BytesIO(data)) as image:
        media_type = _IMAGE_TYPES.get(image.format or "", "application/octet-stream")
    headers = {"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"}
    return Response(data, media_type=media_type, headers=headers)


@router.post("/designs/{design_id}/refresh", status_code=202)
def refresh(design_id: uuid.UUID, access: Editor, db: Db) -> DesignOut:
    """Import again from Figma. Earlier reviews keep the pictures they were made with."""
    design = _find(db, access, design_id)
    db.refresh(design, with_for_update=True)
    if design.source != DesignSource.figma:
        raise HTTPException(409, "Only a design from Figma can be imported again.")
    if design.status in _ACTIVE:
        raise HTTPException(409, "This design is already being imported.")
    if _being_reviewed(db, design):
        raise HTTPException(409, "Wait for the review of this design to finish.")
    design.status, design.error = JobStatus.queued, None
    access.audit(db, "design.refreshed", design.title)
    db.commit()
    enqueue(db, design, import_design)
    return DesignOut.model_validate(design)


@router.delete("/designs/{design_id}", status_code=204)
def delete_design(design_id: uuid.UUID, access: Editor, db: Db) -> None:
    design = _find(db, access, design_id)
    access.audit(db, "design.deleted", design.title)
    folder = design.folder
    db.delete(design)
    db.commit()
    storage.delete_folder(folder)


# --- Reviews ----------------------------------------------------------------------------------------------


@router.post("/designs/{design_id}/reviews", status_code=202)
def start_review(design_id: uuid.UUID, access: Editor, db: Db) -> ReviewOut:
    design = _find(db, access, design_id)
    db.refresh(design, with_for_update=True)  # two clicks must not start two reviews
    if design.status != JobStatus.ready:
        raise HTTPException(409, "This design has not been imported yet.")
    engine = llm.model_name() or RULES_ENGINE
    if design.source == DesignSource.images and engine == RULES_ENGINE:
        raise HTTPException(
            409, "Reviewing pictures needs an AI model. Add a model key on the server, or import from Figma."
        )
    if _being_reviewed(db, design):
        raise HTTPException(409, "A review of this design is already running.")
    review = Analysis(
        project_id=access.project.id,
        design_id=design.id,
        agent=Agent.design_review,
        engine=engine,
        created_by=access.user.id,
    )
    db.add(review)
    access.audit(db, "review.started", design.title)
    db.commit()
    enqueue(db, review, review_design)
    return ReviewOut.model_validate(review)


@router.get("/designs/{design_id}/reviews")
def list_reviews(design_id: uuid.UUID, access: Viewer, db: Db) -> list[ReviewSummary]:
    design = _find(db, access, design_id)
    query = (
        select(Analysis)
        .where(Analysis.design_id == design.id, Analysis.agent == Agent.design_review)
        .options(defer(Analysis.result))
    )
    return [
        ReviewSummary.model_validate(r)
        for r in db.scalars(query.order_by(Analysis.created_at.desc()).limit(100))
    ]


@router.get("/reviews/{review_id}")
def get_review(review_id: uuid.UUID, access: Viewer, db: Db) -> ReviewOut:
    return ReviewOut.model_validate(_find_review(db, access, review_id))


@router.get("/reviews/{review_id}/export.md")
def export(review_id: uuid.UUID, access: Viewer, db: Db) -> Response:
    review = _find_review(db, access, review_id)
    if review.result is None or review.design is None:
        raise HTTPException(409, "This review has no result to export.")
    return Response(
        to_markdown(review.design.title, review.engine, DesignReport(**review.result)),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="design-review.md"'},
    )
