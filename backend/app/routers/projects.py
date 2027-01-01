import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app import knowledge, storage
from app.models import AuditEvent, Document, Membership, Project, Role, User
from app.schemas import AuditOut, MemberOut, Name, ProjectOut, UserOut
from app.security import Access, CurrentUser, Db, Owner, Viewer

router = APIRouter(prefix="/projects", tags=["projects"])


class ProjectIn(BaseModel):
    name: Name
    description: str = Field("", max_length=2000)


class MemberIn(BaseModel):
    email: EmailStr
    role: Role


class RoleIn(BaseModel):
    role: Role


def _out(project: Project, role: str, documents: int) -> ProjectOut:
    return ProjectOut(
        id=project.id,
        name=project.name,
        description=project.description,
        created_at=project.created_at,
        role=Role(role),
        document_count=documents,
    )


def _document_count(db: Db, project_id: uuid.UUID) -> int:
    return db.scalar(select(func.count()).select_from(Document).where(Document.project_id == project_id)) or 0


@router.get("")
def list_projects(db: Db, user: CurrentUser) -> list[ProjectOut]:
    rows = db.execute(
        select(Project, Membership.role, func.count(Document.id))
        .join(Membership, Membership.project_id == Project.id)
        .outerjoin(Document, Document.project_id == Project.id)
        .where(Membership.user_id == user.id)
        .group_by(Project.id, Membership.role)
        .order_by(Project.created_at.desc())
    )
    return [_out(*row) for row in rows]


@router.post("", status_code=201)
def create_project(body: ProjectIn, db: Db, user: CurrentUser) -> ProjectOut:
    project = Project(name=body.name, description=body.description)
    db.add(project)
    db.flush()
    db.add(Membership(project_id=project.id, user_id=user.id, role=Role.owner))
    Access(project, user, Role.owner).audit(db, "project.created", project.name)
    db.commit()
    return _out(project, Role.owner, 0)


@router.get("/{project_id}")
def get_project(access: Viewer, db: Db) -> ProjectOut:
    return _out(access.project, access.role, _document_count(db, access.project.id))


@router.patch("/{project_id}")
def update_project(body: ProjectIn, access: Owner, db: Db) -> ProjectOut:
    access.project.name, access.project.description = body.name, body.description
    access.audit(db, "project.updated", body.name)
    db.commit()
    return _out(access.project, access.role, _document_count(db, access.project.id))


@router.delete("/{project_id}", status_code=204)
def delete_project(access: Owner, db: Db) -> None:
    project = access.project
    keys = db.scalars(select(Document.storage_key).where(Document.project_id == project.id)).all()
    access.audit(db, "project.deleted", project.name)
    db.flush()
    db.delete(project)
    db.commit()
    knowledge.remove_project(project.id)
    for key in keys:
        storage.delete(key)
    for folder in ("designs", "runs", "bugs", "assessments"):
        storage.delete_folder(f"{project.id}/{folder}/")


@router.get("/{project_id}/members")
def list_members(access: Viewer, db: Db) -> list[MemberOut]:
    rows = db.execute(
        select(User, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.project_id == access.project.id)
        .order_by(User.name)
    )
    return [MemberOut(user=UserOut.model_validate(user), role=Role(role)) for user, role in rows]


@router.post("/{project_id}/members", status_code=201)
def add_member(body: MemberIn, access: Owner, db: Db) -> MemberOut:
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None:
        raise HTTPException(404, "No account uses this email. Ask them to sign up first, then add them.")
    if db.get(Membership, (access.project.id, user.id)):
        raise HTTPException(409, f"{user.name} is already in this project.")
    db.add(Membership(project_id=access.project.id, user_id=user.id, role=body.role))
    access.audit(db, "member.added", f"{user.email} as {body.role}")
    db.commit()
    return MemberOut(user=UserOut.model_validate(user), role=body.role)


def _change_member(access: Access, db: Db, user_id: uuid.UUID, loses_ownership: bool) -> Membership:
    """Find a member, refusing a change that would leave the project without an owner."""
    # Locking every owner row stops two owners from removing each other at the same moment.
    owners = db.scalars(
        select(Membership.user_id)
        .where(Membership.project_id == access.project.id, Membership.role == Role.owner)
        .with_for_update()
    ).all()
    member = db.get(Membership, (access.project.id, user_id), populate_existing=True)
    if member is None:
        raise HTTPException(404, "This person is not in the project.")
    if loses_ownership and list(owners) == [user_id]:
        raise HTTPException(409, "A project needs at least one owner. Make someone else an owner first.")
    return member


@router.patch("/{project_id}/members/{user_id}")
def change_role(user_id: uuid.UUID, body: RoleIn, access: Owner, db: Db) -> MemberOut:
    member = _change_member(access, db, user_id, loses_ownership=body.role != Role.owner)
    member.role = body.role
    access.audit(db, "member.role_changed", f"{member.user.email} to {body.role}")
    db.commit()
    return MemberOut(user=UserOut.model_validate(member.user), role=body.role)


@router.delete("/{project_id}/members/{user_id}", status_code=204)
def remove_member(user_id: uuid.UUID, access: Owner, db: Db) -> None:
    member = _change_member(access, db, user_id, loses_ownership=True)
    access.audit(db, "member.removed", member.user.email)
    db.delete(member)
    db.commit()


@router.get("/{project_id}/activity")
def activity(access: Owner, db: Db, before: int | None = None) -> list[AuditOut]:
    query = (
        select(AuditEvent)
        .options(joinedload(AuditEvent.user))
        .where(AuditEvent.project_id == access.project.id)
    )
    if before is not None:
        query = query.where(AuditEvent.id < before)
    return [AuditOut.model_validate(e) for e in db.scalars(query.order_by(AuditEvent.id.desc()).limit(50))]
