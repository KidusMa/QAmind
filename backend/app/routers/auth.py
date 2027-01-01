import logging
from typing import Annotated

from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import APIRouter, Cookie, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from httpx2 import HTTPError
from pydantic import AfterValidator, BaseModel, EmailStr, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app import security
from app.config import get_settings
from app.models import LoginSession, User
from app.schemas import Name, UserOut
from app.security import CurrentUser, Db

log = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

Email = Annotated[EmailStr, AfterValidator(str.lower)]


class Register(BaseModel):
    name: Name
    email: Email
    password: str = Field(min_length=10, max_length=200)


class Login(BaseModel):
    email: Email
    password: str = Field(max_length=200)


class Options(BaseModel):
    signup: bool
    oidc_name: str | None
    max_upload_mb: int


@router.get("/options")
def options() -> Options:
    s = get_settings()
    return Options(
        signup=s.allow_signup,
        oidc_name=s.oidc_name if s.oidc_enabled else None,
        max_upload_mb=s.max_upload_mb,
    )


@router.post("/register", status_code=201)
def register(body: Register, response: Response, db: Db) -> UserOut:
    if not get_settings().allow_signup:
        raise HTTPException(403, "Sign-up is turned off. Ask your administrator for an account.")
    user = User(name=body.name, email=body.email, password_hash=security.hash_password(body.password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, "An account with this email already exists. Sign in instead.") from None
    security.start_session(db, response, user)
    db.commit()
    return UserOut.model_validate(user)


@router.post("/login")
def login(body: Login, response: Response, db: Db) -> UserOut:
    security.check_login_allowed(body.email)
    user = db.scalar(select(User).where(User.email == body.email))
    if not security.password_matches(user, body.password):
        security.record_login_failure(body.email)
        raise HTTPException(401, "The email or password is wrong.")
    security.clear_login_failures(body.email)
    security.start_session(db, response, user)
    db.commit()
    return UserOut.model_validate(user)


@router.post("/logout", status_code=204)
def logout(response: Response, db: Db, qamind_session: Annotated[str | None, Cookie()] = None) -> None:
    security.end_session(db, response, qamind_session)
    db.commit()


@router.get("/me")
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


_oauth: OAuth | None = None


def _oidc():
    global _oauth
    s = get_settings()
    if not s.oidc_enabled:
        raise HTTPException(404, "Single sign-on is not set up.")
    if _oauth is None:
        _oauth = OAuth()
        _oauth.register(
            "oidc",
            server_metadata_url=s.oidc_discovery_url,
            client_id=s.oidc_client_id,
            client_secret=s.oidc_client_secret,
            issuer=s.oidc_issuer,
            client_kwargs={"scope": "openid email profile", "code_challenge_method": "S256"},
        )
    return _oauth.oidc


@router.get("/oidc/login")
async def oidc_login(request: Request):
    home = get_settings().public_url
    client = _oidc()
    try:
        return await client.authorize_redirect(request, home + "/api/auth/oidc/callback")
    except (OAuthError, HTTPError):
        log.exception("the identity provider is unreachable or set up differently")
        return RedirectResponse(f"{home}/login?error=sso", 303)


@router.get("/oidc/callback")
async def oidc_callback(request: Request, db: Db):
    home = get_settings().public_url
    try:
        token = await _oidc().authorize_access_token(request)
    except (OAuthError, HTTPError):
        log.exception("single sign-on failed")
        return RedirectResponse(f"{home}/login?error=sso", 303)
    user = _user_from_claims(db, token["userinfo"])
    if user is None:
        return RedirectResponse(f"{home}/login?error=sso-email", 303)
    response = RedirectResponse(home, 303)
    security.start_session(db, response, user)
    db.commit()
    return response


def _user_from_claims(db: Db, claims: dict) -> User | None:
    issuer, subject = claims["iss"], claims["sub"]
    user = db.scalar(select(User).where(User.oidc_issuer == issuer, User.oidc_subject == subject))
    if user:
        return user
    email = str(claims.get("email") or "").lower()
    if not email or not claims.get("email_verified"):
        return None
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user is None:
        user = User(email=email, name=claims.get("name") or email.split("@")[0])
        db.add(user)
    elif user.oidc_subject:
        return None  # already linked to a different identity
    else:
        # The password account never proved it owns this email, so whoever made it must lose access.
        user.password_hash = None
        db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
    user.oidc_issuer, user.oidc_subject = issuer, subject
    db.flush()
    return user
