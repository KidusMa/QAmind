import base64
import hashlib
import json
import secrets
import uuid
from datetime import timedelta
from functools import lru_cache
from typing import Annotated

import redis
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet, InvalidToken  # installed with authlib
from fastapi import Cookie, Depends, HTTPException, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import AuditEvent, LoginSession, Membership, Project, Role, User, now

COOKIE = "qamind_session"
_hasher = PasswordHasher()
# Verified against when the account does not exist, so that response time does not reveal it.
_dummy_hash = _hasher.hash(secrets.token_hex(16))
_ROLE_ORDER = [Role.viewer, Role.editor, Role.owner]


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def password_matches(user: User | None, password: str) -> bool:
    stored = user.password_hash if user else None
    try:
        _hasher.verify(stored or _dummy_hash, password)
    except (VerificationError, InvalidHashError):
        return False
    return stored is not None


@lru_cache
def _vault() -> Fernet:
    key = hashlib.sha256(b"qamind stored secrets:" + get_settings().secret_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(secret: str) -> str:
    """For secrets that have to be used again, such as access tokens. Tied to QAMIND_SECRET_KEY."""
    return _vault().encrypt(secret.encode()).decode()


def decrypt(stored: str) -> str | None:
    """None if QAMIND_SECRET_KEY has changed since."""
    try:
        return _vault().decrypt(stored.encode()).decode()
    except InvalidToken:
        return None


def read_variables(stored: str | None) -> dict[str, str]:
    """The variables of a test environment."""
    return json.loads(decrypt(stored) or "{}") if stored else {}


@lru_cache
def get_redis() -> redis.Redis:
    return redis.Redis.from_url(get_settings().redis_url)


def _failure_key(email: str) -> str:
    return "login-failures:" + hashlib.sha256(email.encode()).hexdigest()


def check_login_allowed(email: str) -> None:
    count = get_redis().get(_failure_key(email))
    if count and int(count) >= get_settings().login_max_failures:
        raise HTTPException(429, "Too many failed sign-ins for this email. Try again in 15 minutes.")


def record_login_failure(email: str) -> None:
    key = _failure_key(email)
    with get_redis().pipeline() as pipe:
        pipe.incr(key)
        pipe.expire(key, get_settings().login_window_seconds, nx=True)
        pipe.execute()


def clear_login_failures(email: str) -> None:
    get_redis().delete(_failure_key(email))


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_key() -> tuple[str, str]:
    """A key for a pipeline, and the hash to store."""
    token = "qam_" + secrets.token_urlsafe(32)
    return token, hash_token(token)


def start_session(db: Session, response: Response, user: User) -> None:
    settings = get_settings()
    lifetime = timedelta(days=settings.session_days)
    token = secrets.token_urlsafe(32)
    db.execute(delete(LoginSession).where(LoginSession.expires_at < now()))
    db.add(LoginSession(token_hash=hash_token(token), user_id=user.id, expires_at=now() + lifetime))
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(lifetime.total_seconds()),
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )


def end_session(db: Session, response: Response, token: str | None) -> None:
    if token:
        db.execute(delete(LoginSession).where(LoginSession.token_hash == hash_token(token)))
    response.delete_cookie(COOKIE)


Db = Annotated[Session, Depends(get_db)]


def current_user(db: Db, qamind_session: Annotated[str | None, Cookie()] = None) -> User:
    if qamind_session:
        found = db.get(LoginSession, hash_token(qamind_session))
        if found and found.expires_at > now():
            return found.user
    raise HTTPException(401, "Sign in to continue.")


CurrentUser = Annotated[User, Depends(current_user)]


class Access:
    """The project named in the path, plus the caller and their role in it."""

    def __init__(self, project: Project, user: User, role: Role):
        self.project, self.user, self.role = project, user, role

    def audit(self, db: Session, action: str, target: str = "") -> None:
        db.add(
            AuditEvent(project_id=self.project.id, user_id=self.user.id, action=action, target=target[:400])
        )


def require(minimum: Role):
    def dependency(project_id: uuid.UUID, db: Db, user: CurrentUser) -> Access:
        row = db.execute(
            select(Project, Membership.role)
            .join(Membership, Membership.project_id == Project.id)
            .where(Project.id == project_id, Membership.user_id == user.id)
        ).first()
        if row is None:
            # Same answer for "does not exist" and "not yours".
            raise HTTPException(404, "Project not found.")
        role = Role(row.role)
        if _ROLE_ORDER.index(role) < _ROLE_ORDER.index(minimum):
            raise HTTPException(403, f"This needs the {minimum} role in the project. You have {role}.")
        return Access(row.Project, user, role)

    return Depends(dependency)


Viewer = Annotated[Access, require(Role.viewer)]
Editor = Annotated[Access, require(Role.editor)]
Owner = Annotated[Access, require(Role.owner)]
