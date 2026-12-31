import hmac
import logging
import secrets
import time
from collections.abc import Awaitable, Callable, Iterator
from datetime import UTC, datetime, timedelta
from threading import BoundedSemaphore
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from sqlalchemy import delete, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.config import get_settings
from app.db import get_engine, session_factory
from app.jobs import check_login_budget, get_redis
from app.logging_config import configure_logging
from app.models import AuthSession, User
from app.schemas import AuthResponse, HealthResponse, LoginRequest, UserResponse
from app.security import DUMMY_HASH, csrf_token, password_hasher, token_hash, verify_password

configure_logging()
settings = get_settings()
app = FastAPI(
    title="Fantasy OS",
    docs_url=None if settings.environment == "production" else "/docs",
    redoc_url=None,
    openapi_url=None if settings.environment == "production" else "/openapi.json",
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts)
logger = logging.getLogger("fantasy.api")
COOKIE = "fantasy_session"
login_slots = BoundedSemaphore(2)


@app.middleware("http")
async def request_context(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    request_id, start = str(uuid4()), time.monotonic()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["Cache-Control"] = (
        "private, no-store" if request.url.path.endswith("/media") else "no-store"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    logger.info(
        "request_completed",
        extra={
            "request_id": request_id,
            "method": request.method,
            "status": response.status_code,
            "duration_ms": round((time.monotonic() - start) * 1000),
        },
    )
    return response


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse({"detail": "Girdi bilgilerini kontrol edin."}, status_code=422)


@app.exception_handler(SQLAlchemyError)
async def database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.error("database_unavailable")
    return JSONResponse({"detail": "Hizmet geçici olarak kullanılamıyor."}, status_code=503)


def db_session() -> Iterator[Session]:
    with session_factory() as db:
        yield db


DB = Annotated[Session, Depends(db_session)]


def require_origin(request: Request) -> None:
    if request.headers.get("origin") not in settings.allowed_origins:
        raise HTTPException(403, "İstek kaynağına izin verilmiyor.")


def current_session(request: Request, db: Session) -> tuple[AuthSession, User, str]:
    token = request.cookies.get(COOKIE, "")
    if not token or len(token) > 128:
        raise HTTPException(401, "Oturum açmanız gerekiyor.")
    session = db.get(AuthSession, token_hash(token))
    if not session:
        raise HTTPException(401, "Oturum açmanız gerekiyor.")
    expires = (
        session.expires_at.replace(tzinfo=UTC)
        if session.expires_at.tzinfo is None
        else session.expires_at
    )
    user = db.get(User, session.user_id)
    if expires <= datetime.now(UTC) or not user or not user.is_active:
        raise HTTPException(401, "Oturumunuz sona erdi.")
    return session, user, token


@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok")


@app.get("/api/ready", response_model=HealthResponse)
def ready(response: Response) -> HealthResponse:
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT version_num FROM alembic_version"))
            connection.execute(select(User.id).limit(1))
        get_redis().ping()
    except (SQLAlchemyError, RedisError):
        response.status_code = 503
        return HealthResponse(status="unavailable")
    return HealthResponse(status="ok")


@app.post("/api/auth/login", response_model=AuthResponse)
def login(body: LoginRequest, request: Request, response: Response, db: DB) -> AuthResponse:
    require_origin(request)
    email = str(body.email).casefold()
    try:
        if not check_login_budget(email):
            raise HTTPException(
                429,
                "Çok fazla deneme. Lütfen daha sonra tekrar deneyin.",
                headers={"Retry-After": "300"},
            )
    except RedisError as exc:
        raise HTTPException(503, "Oturum hizmeti geçici olarak kullanılamıyor.") from exc
    user = db.scalar(select(User).where(User.email == email))
    if not login_slots.acquire(blocking=False):
        raise HTTPException(
            429, "Oturum hizmeti meşgul. Lütfen tekrar deneyin.", headers={"Retry-After": "2"}
        )
    try:
        valid = verify_password(
            user.password_hash if user else DUMMY_HASH, body.password.get_secret_value()
        )
    finally:
        login_slots.release()
    if not valid or not user or not user.is_active:
        raise HTTPException(401, "E-posta veya parola hatalı.")
    if password_hasher.check_needs_rehash(user.password_hash):
        user.password_hash = password_hasher.hash(body.password.get_secret_value())
    # Revoke prior browser session on reauthentication and prune expired sessions.
    old_token = request.cookies.get(COOKIE, "")
    if old_token:
        db.execute(delete(AuthSession).where(AuthSession.token_hash == token_hash(old_token)))
    db.execute(delete(AuthSession).where(AuthSession.expires_at <= datetime.now(UTC)))
    token = secrets.token_urlsafe(32)
    db.add(
        AuthSession(
            token_hash=token_hash(token),
            user_id=user.id,
            expires_at=datetime.now(UTC) + timedelta(seconds=settings.session_ttl_seconds),
        )
    )
    db.commit()
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        secure=settings.environment == "production",
        samesite="lax",
        path="/",
        max_age=settings.session_ttl_seconds,
    )
    return AuthResponse(user=UserResponse.model_validate(user), csrf_token=csrf_token(token))


@app.get("/api/auth/me", response_model=AuthResponse)
def me(request: Request, db: DB) -> AuthResponse:
    _, user, token = current_session(request, db)
    return AuthResponse(user=UserResponse.model_validate(user), csrf_token=csrf_token(token))


@app.post("/api/auth/logout", status_code=204)
def logout(request: Request, db: DB) -> Response:
    require_origin(request)
    session, _, token = current_session(request, db)
    if not hmac.compare_digest(request.headers.get("X-CSRF-Token", ""), csrf_token(token)):
        raise HTTPException(403, "Güvenlik doğrulaması başarısız.")
    db.delete(session)
    db.commit()
    response = Response(status_code=204)
    response.delete_cookie(
        COOKIE, path="/", secure=settings.environment == "production", httponly=True, samesite="lax"
    )
    return response


from app.lore.api import router as lore_router  # noqa: E402
from app.lore.document import LoreError  # noqa: E402


@app.exception_handler(LoreError)
async def lore_error(request: Request, exc: LoreError) -> JSONResponse:
    return JSONResponse({"detail": exc.message, "code": exc.code}, status_code=exc.status)


app.include_router(lore_router)

from app.runtime.api import router as runtime_router  # noqa: E402

app.include_router(runtime_router)

from app.speech.api import router as speech_router  # noqa: E402

app.include_router(speech_router)

from app.visual.api import router as visual_router  # noqa: E402

app.include_router(visual_router)
