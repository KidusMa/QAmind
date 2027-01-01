"""The dashboard, what a release has to meet, feedback on the agents, and keys for build pipelines."""

import uuid
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app import learning, release
from app.models import ApiKey, Feedback, ReleaseGate
from app.schemas import FeedbackOut, KeyOut
from app.security import Db, Editor, Owner, Viewer, new_key

router = APIRouter(prefix="/projects/{project_id}", tags=["release"])


@router.get("/dashboard")
def dashboard(access: Viewer, db: Db) -> dict[str, Any]:
    return release.dashboard(db, access.project.id)


class GateIn(BaseModel):
    pass_rate: int = Field(ge=0, le=100)
    severity: Literal["low", "medium", "high", "critical"]


@router.get("/release-gate")
def get_gate(access: Viewer, db: Db) -> GateIn:
    gate = release.gate_of(db, access.project.id)
    return GateIn(pass_rate=gate.pass_rate, severity=gate.severity)  # type: ignore[arg-type]


@router.put("/release-gate")
def set_gate(body: GateIn, access: Owner, db: Db) -> GateIn:
    db.merge(ReleaseGate(project_id=access.project.id, **body.model_dump()))
    access.audit(db, "gate.changed", f"{body.pass_rate}% passed, no open bug from {body.severity} up")
    db.commit()
    return body


# --- Feedback ---------------------------------------------------------------------------------------------


class FeedbackIn(BaseModel):
    agent: Literal[
        "requirements",
        "design_review",
        "failures",
        "duplicates",
        "regression",
        "performance",
        "security",
        "visual",
    ]
    subject: str = Field(min_length=1, max_length=2000, description="What the agent said.")
    right: bool
    note: str = Field("", max_length=2000)


@router.get("/feedback")
def list_feedback(access: Viewer, db: Db) -> list[FeedbackOut]:
    query = select(Feedback).where(Feedback.project_id == access.project.id)
    query = query.order_by(Feedback.created_at.desc()).limit(1000)
    return [FeedbackOut.model_validate(f) for f in db.scalars(query)]


@router.put("/feedback")
def give_feedback(body: FeedbackIn, access: Editor, db: Db) -> FeedbackOut:
    row = learning.judge(db, access.project.id, **body.model_dump(), user_id=access.user.id)
    db.commit()
    return FeedbackOut.model_validate(row)


@router.delete("/feedback/{feedback_id}", status_code=204)
def delete_feedback(feedback_id: uuid.UUID, access: Editor, db: Db) -> None:
    row = db.get(Feedback, feedback_id)
    if row is None or row.project_id != access.project.id:
        raise HTTPException(404, "Feedback not found.")
    db.delete(row)
    db.commit()


# --- Keys for pipelines -----------------------------------------------------------------------------------


class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=200, pattern=r"\S")


class NewKey(KeyOut):
    token: str


@router.get("/keys")
def list_keys(access: Owner, db: Db) -> list[KeyOut]:
    query = select(ApiKey).where(ApiKey.project_id == access.project.id).order_by(ApiKey.created_at)
    return [KeyOut.model_validate(k) for k in db.scalars(query)]


@router.post("/keys", status_code=201)
def create_key(body: KeyIn, access: Owner, db: Db) -> NewKey:
    """The token is in this answer only. Afterwards, nobody can read it."""
    token, token_hash = new_key()
    row = ApiKey(
        project_id=access.project.id,
        name=body.name.strip(),
        token_hash=token_hash,
        created_by=access.user.id,
    )
    db.add(row)
    access.audit(db, "key.created", row.name)
    db.commit()
    return NewKey(**KeyOut.model_validate(row).model_dump(), token=token)


@router.delete("/keys/{key_id}", status_code=204)
def delete_key(key_id: uuid.UUID, access: Owner, db: Db) -> None:
    row = db.get(ApiKey, key_id)
    if row is None or row.project_id != access.project.id:
        raise HTTPException(404, "Key not found.")
    access.audit(db, "key.deleted", row.name)
    db.delete(row)
    db.commit()
