"""Passwords, sessions, CSRF, personal access tokens and the owner account."""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from dataclasses import dataclass
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, Request, Response
from sqlalchemy import delete, func, select

from lucid_core.config import get_settings
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError
from lucid_core.models import ApiToken, LoginAttempt, LoginSession, User, now

log = logging.getLogger("lucid.security")

COOKIE = "lucid_session"
TOKEN_PREFIX = "lucid_pat_"  # noqa: S105
MIN_PASSWORD_LENGTH = 12
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

_hasher = PasswordHasher()  # Argon2id by default
# Checked when the email is unknown, so both failures take the same time.
_DUMMY_HASH = _hasher.hash(secrets.token_hex(16))
# Local mode without LUCID_SESSION_SECRET: sessions last until the next restart.
_EPHEMERAL_SECRET = secrets.token_hex(32)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _sign(value: str) -> str:
    secret = get_settings().session_secret or _EPHEMERAL_SECRET
    return hmac.new(secret.encode(), value.encode(), hashlib.sha256).hexdigest()


def csrf_token(session_token: str) -> str:
    return _sign("csrf:" + session_token)


def bootstrap_owner() -> None:
    """Create or update the owner from the environment. A changed password ends open sessions."""
    settings = get_settings()
    email = settings.admin_email.strip().lower()
    if not (email and settings.admin_password_hash):
        log.warning(
            "No owner account configured. Set LUCID_ADMIN_EMAIL and LUCID_ADMIN_PASSWORD_HASH "
            "(make one with `uv run lucid-hash-password`) to be able to sign in."
        )
        return
    with write_session() as session:
        user = session.scalar(select(User).where(User.email == email))
        if user is None:
            session.add(User(email=email, password_hash=settings.admin_password_hash))
        elif user.password_hash != settings.admin_password_hash:
            user.password_hash = settings.admin_password_hash
            session.execute(delete(LoginSession).where(LoginSession.user_id == user.id))


def check_rate_limit(key: str, limit: int | None = None) -> None:
    """Sliding window over recent attempts, stored in the database so restarts don't reset it."""
    settings = get_settings()
    cap = settings.login_rate_limit if limit is None else limit
    window_start = now() - settings.login_rate_window_sec
    with write_session() as session:
        session.execute(delete(LoginAttempt).where(LoginAttempt.at <= window_start))
        count, oldest = session.execute(
            select(func.count(), func.min(LoginAttempt.at)).where(LoginAttempt.key == key)
        ).one()
        if count < cap:
            session.add(LoginAttempt(key=key, at=now()))
            return
    wait = max(1, oldest - window_start)
    raise LucidError(
        429,
        "rate_limited",
        f"Too many attempts. Try again in {wait // 60 + 1} min.",
        retry_after=wait,
    )


def clear_rate_limit(key: str) -> None:
    with write_session() as session:
        session.execute(delete(LoginAttempt).where(LoginAttempt.key == key))


def start_session(user: User, response: Response) -> str:
    """Set the session cookie and return the matching CSRF token."""
    token = secrets.token_urlsafe(32)
    lifetime = get_settings().session_days * 86400
    csrf = csrf_token(token)
    with write_session() as session:
        session.execute(delete(LoginSession).where(LoginSession.expires_at <= now()))
        session.add(
            LoginSession(
                user_id=user.id,
                token_hash=_sign(token),
                csrf_token_hash=sha256(csrf),
                expires_at=now() + lifetime,
            )
        )
    # Browsers accept Secure cookies on http://localhost, so this is always on.
    response.set_cookie(
        COOKIE, token, max_age=lifetime, path="/", secure=True, httponly=True, samesite="lax"
    )
    return csrf


@dataclass
class Principal:
    user: User
    scopes: frozenset[str] | None  # None: a signed-in browser session, which can do everything
    session_id: str | None = None


def check_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin and origin not in get_settings().origins:
        raise LucidError(403, "csrf", "This request came from another site.")


def _from_token(raw: str) -> Principal:
    with write_session() as session:
        row = session.scalar(select(ApiToken).where(ApiToken.token_hash == sha256(raw)))
        if row is None or row.revoked_at or row.expires_at <= now():
            raise LucidError(401, "invalid_token", "This access token is not valid.")
        row.last_used_at = now()
        user = session.get_one(User, row.user_id)
        return Principal(user, frozenset(row.scopes))


def _from_cookie(request: Request) -> Principal:
    token = request.cookies.get(COOKIE)
    if not token:
        raise LucidError(401, "signed_out", "Sign in to continue.")
    with read_session() as session:
        row = session.scalar(select(LoginSession).where(LoginSession.token_hash == _sign(token)))
        if row is None or row.expires_at <= now():
            raise LucidError(401, "signed_out", "Your session has ended. Sign in again.")
        user = session.get_one(User, row.user_id)
    if request.method not in SAFE_METHODS:
        check_origin(request)
        sent = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(sha256(sent), row.csrf_token_hash):
            raise LucidError(403, "csrf", "This page is out of date. Reload it and try again.")
    return Principal(user, None, row.id)


def authenticate(request: Request) -> Principal:
    scheme, _, credentials = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer":
        return _from_cookie(request)
    principal = _from_token(credentials.strip())
    needed = "read" if request.method in SAFE_METHODS else "write"
    if needed not in (principal.scopes or ()):
        raise LucidError(403, "missing_scope", f"This access token needs the '{needed}' scope.")
    return principal


def current_user(principal: Annotated[Principal, Depends(authenticate)]) -> User:
    return principal.user


def session_only(principal: Annotated[Principal, Depends(authenticate)]) -> Principal:
    """Account settings (keys, passkeys, tokens) can't be changed with an access token."""
    if principal.scopes is not None:
        raise LucidError(403, "session_required", "Sign in with a browser to manage the account.")
    return principal


CurrentUser = Annotated[User, Depends(current_user)]
BrowserSession = Annotated[Principal, Depends(session_only)]
