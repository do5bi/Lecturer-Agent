from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
from secrets import compare_digest, token_urlsafe
from threading import BoundedSemaphore
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.security import APIKeyCookie
from pwdlib import PasswordHash
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy import delete, select, update

from app.core.database import DbSession
from app.core.identity import User, UserSession, utc_now


router = APIRouter(prefix="/auth", tags=["Shared authentication"])
COOKIE_NAME = "lecturer_agent_session"
SESSION_SECONDS = 8 * 60 * 60
SESSION_COOKIE = APIKeyCookie(name=COOKIE_NAME, auto_error=False, description="HttpOnly session from the login endpoint.")
passwords = PasswordHash.recommended()
dummy_password_hash = passwords.hash(token_urlsafe(32))
password_work_slots = BoundedSemaphore(2)


@contextmanager
def password_work():
    if not password_work_slots.acquire(blocking=False):
        raise HTTPException(429, "Password verification is busy. Try again shortly.", headers={"Retry-After": "1"})
    try:
        yield
    finally:
        password_work_slots.release()


def token_digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


class LoginBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    password: SecretStr = Field(min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return value.strip().lower() if isinstance(value, str) else value


class IdentityView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    display_name: str
    role: Literal["lecturer", "student"]


class SessionView(BaseModel):
    user: IdentityView
    csrf_token: str


@dataclass(frozen=True)
class Identity:
    user: User
    session: UserSession


def current_identity(
    db: DbSession,
    token: Annotated[str | None, Depends(SESSION_COOKIE)],
) -> Identity:
    if token and len(token) == 43 and token.isascii():
        record = db.execute(
            select(User, UserSession)
            .join(UserSession, UserSession.user_id == User.id)
            .where(UserSession.token_hash == token_digest(token), UserSession.expires_at > utc_now(), User.is_active)
        ).one_or_none()
        if record:
            return Identity(*record)
    raise HTTPException(401, "Sign in to continue.")


CurrentIdentity = Annotated[Identity, Depends(current_identity)]


def require_lecturer(identity: CurrentIdentity) -> Identity:
    if identity.user.role != "lecturer":
        raise HTTPException(403, "A lecturer account is required.")
    return identity


Lecturer = Annotated[Identity, Depends(require_lecturer)]


def verify_csrf(identity: Identity, token: str | None) -> None:
    if token is None or not token.isascii() or not compare_digest(identity.session.csrf_token, token):
        raise HTTPException(403, "The request verification token is missing or invalid.")


CsrfHeader = Annotated[str | None, Header(alias="X-CSRF-Token", max_length=64)]


def require_lecturer_write(lecturer: Lecturer, csrf: CsrfHeader = None) -> Identity:
    verify_csrf(lecturer, csrf)
    return lecturer


LecturerWrite = Annotated[Identity, Depends(require_lecturer_write)]


def session_view(identity: Identity) -> SessionView:
    return SessionView(user=IdentityView.model_validate(identity.user), csrf_token=identity.session.csrf_token)


@router.post("/login", response_model=SessionView, responses={401: {"description": "Invalid credentials"}, 403: {"description": "Missing login request header"}})
def login(
    body: LoginBody,
    request: Request,
    response: Response,
    db: DbSession,
    login_request: Annotated[str | None, Header(alias="X-Lecturer-Request")] = None,
) -> SessionView:
    # A cross-origin HTML form cannot send the required custom header.
    if login_request != "1":
        raise HTTPException(403, "The login request header is missing or invalid.")
    user = db.scalar(select(User).where(User.email == body.email))
    with password_work():
        valid, refresh_hash = passwords.verify_and_update(
            body.password.get_secret_value(), user.password_hash if user else dummy_password_hash,
        )
    if not valid or user is None or not user.is_active:
        raise HTTPException(401, "Email or password is incorrect.")

    # Serialize session creation with password changes and verify the hash is still current.
    previous_hash = user.password_hash
    user_id = user.id
    db.rollback()
    matched = db.execute(update(User).where(
        User.id == user_id, User.is_active, User.password_hash == previous_hash,
    ).values(password_hash=refresh_hash or previous_hash)).rowcount
    if matched != 1:
        raise HTTPException(401, "Email or password is incorrect.")
    old_token = request.cookies.get(COOKIE_NAME)
    if old_token and len(old_token) == 43 and old_token.isascii():
        db.execute(delete(UserSession).where(UserSession.token_hash == token_digest(old_token)))
    now = utc_now()
    db.execute(delete(UserSession).where(UserSession.expires_at <= now))
    token = token_urlsafe(32)
    session = UserSession(
        token_hash=token_digest(token), user_id=user.id, csrf_token=token_urlsafe(32),
        created_at=now, expires_at=now + timedelta(seconds=SESSION_SECONDS),
    )
    db.add(session)
    result = session_view(Identity(user, session))
    db.commit()
    response.set_cookie(
        COOKIE_NAME, token, max_age=SESSION_SECONDS, httponly=True, samesite="lax",
        secure=request.app.state.settings.session_cookie_secure or request.url.scheme == "https",
    )
    response.headers["Cache-Control"] = "no-store"
    return result


@router.get("/session", response_model=SessionView, responses={401: {"description": "Session missing or expired"}})
def read_session(identity: CurrentIdentity, response: Response) -> SessionView:
    response.headers["Cache-Control"] = "no-store"
    return session_view(identity)


@router.post("/logout", status_code=204, responses={401: {"description": "Session missing or expired"}, 403: {"description": "Invalid CSRF token"}})
def logout(request: Request, db: DbSession, identity: CurrentIdentity, csrf: CsrfHeader = None) -> Response:
    verify_csrf(identity, csrf)
    db.delete(identity.session)
    db.commit()
    response = Response(status_code=204, headers={"Cache-Control": "no-store"})
    response.delete_cookie(
        COOKIE_NAME, httponly=True, samesite="lax",
        secure=request.app.state.settings.session_cookie_secure or request.url.scheme == "https",
    )
    return response
