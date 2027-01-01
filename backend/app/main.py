import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.middleware.sessions import SessionMiddleware

from app import knowledge, llm
from app.config import get_settings
from app.db import get_engine
from app.logs import configure_logging
from app.routers import (
    analyses,
    assessments,
    auth,
    bugs,
    changes,
    ci,
    designs,
    documents,
    projects,
    release,
    runs,
    tests,
)
from app.routers import knowledge as knowledge_routes
from app.security import get_redis

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    configure_logging()
    log.info("model: %s", llm.model_name() or "none, using fixed rules")  # also fails early on a bad setup
    yield


app = FastAPI(
    title="QAMind AI",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)
# Only holds the state of a single sign-on in progress. Logins themselves are rows in the database.
app.add_middleware(
    SessionMiddleware,
    secret_key=get_settings().secret_key,
    session_cookie="qamind_sso",
    max_age=600,
    same_site="lax",
    https_only=get_settings().cookie_secure,
)
for module in (
    auth,
    projects,
    documents,
    analyses,
    designs,
    tests,
    runs,
    bugs,
    changes,
    release,
    assessments,
    ci,
    knowledge_routes,
):
    app.include_router(module.router, prefix="/api")


@app.exception_handler(Exception)
async def unexpected(request: Request, exc: Exception) -> JSONResponse:
    log.exception("unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse({"detail": "Something went wrong on the server. Try again."}, 500)


@app.get("/api/health", tags=["operations"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/ready", tags=["operations"])
def ready() -> dict[str, str]:
    """Checks every service a request depends on."""

    def database() -> None:
        with get_engine().connect() as connection:
            connection.execute(text("select 1"))

    state = {}
    for name, check in {
        "database": database,
        "redis": lambda: get_redis().ping(),
        "qdrant": knowledge.ping,
    }.items():
        try:
            check()
            state[name] = "ok"
        except Exception:
            log.exception("%s is not ready", name)
            state[name] = "unavailable"
    if "unavailable" in state.values():
        raise HTTPException(503, state)
    return state
