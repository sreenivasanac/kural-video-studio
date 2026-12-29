"""Sign-in, passkeys and personal access tokens."""

from __future__ import annotations

import json
import secrets
from typing import Any, Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from webauthn import (
    base64url_to_bytes,
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import bytes_to_base64url
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from lucid_api.security import (
    COOKIE,
    TOKEN_PREFIX,
    BrowserSession,
    authenticate,
    check_origin,
    check_rate_limit,
    clear_rate_limit,
    csrf_token,
    session_only,
    sha256,
    start_session,
    verify_password,
)
from lucid_core.config import APP_NAME, get_settings
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError, not_found
from lucid_core.models import ApiToken, LoginSession, Passkey, PasskeyChallenge, User, now

router = APIRouter(prefix="/api/auth", tags=["auth"])

CHALLENGE_TTL_SEC = 300


class Login(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=1024)


class UserOut(BaseModel):
    id: str
    email: str


class SessionOut(BaseModel):
    user: UserOut
    csrf_token: str


class PasskeyOptions(BaseModel):
    challenge_id: str
    public_key: dict[str, Any]


class PasskeyAnswer(BaseModel):
    challenge_id: str
    credential: dict[str, Any]
    label: str = Field("Passkey", min_length=1, max_length=60)


class PasskeyOut(BaseModel):
    id: str
    label: str
    created_at: int
    last_used_at: int | None


class TokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    scopes: list[Literal["read", "write"]] = Field(min_length=1)
    expires_in_days: int = Field(90, ge=1, le=365)


class TokenOut(BaseModel):
    id: str
    name: str
    prefix: str
    scopes: list[str]
    created_at: int
    expires_at: int
    last_used_at: int | None


class NewTokenOut(TokenOut):
    token: str  # shown once


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _signed_in(user: User, response: Response) -> SessionOut:
    csrf = start_session(user, response)
    return SessionOut(user=UserOut(id=user.id, email=user.email), csrf_token=csrf)


@router.post("/login")
def login(body: Login, request: Request, response: Response) -> SessionOut:
    check_origin(request)
    email = body.email.strip().lower()
    ip = _client_ip(request)
    rate_key = f"{ip}|{email}"
    check_rate_limit(f"ip|{ip}", limit=get_settings().login_rate_limit * 4)
    check_rate_limit(rate_key)
    with read_session() as session:
        user = session.scalar(select(User).where(User.email == email))
    if not verify_password(user.password_hash if user else None, body.password) or not user:
        raise LucidError(401, "bad_login", "That email and password don't match.")
    clear_rate_limit(rate_key)
    return _signed_in(user, response)


@router.post("/logout", status_code=204)
def logout(principal: BrowserSession, response: Response) -> None:
    with write_session() as session:
        session.execute(delete(LoginSession).where(LoginSession.id == principal.session_id))
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="lax")


@router.get("/session")
def current_session(request: Request) -> SessionOut | None:
    """Who is signed in, or null. Public pages ask too, so being signed out is an answer, not an error."""
    try:
        principal = session_only(authenticate(request))
    except LucidError:
        return None
    return me(principal, request)


@router.get("/me")
def me(principal: BrowserSession, request: Request) -> SessionOut:
    user = principal.user
    return SessionOut(
        user=UserOut(id=user.id, email=user.email), csrf_token=csrf_token(request.cookies[COOKIE])
    )


# Passkeys ---------------------------------------------------------------------------------------


def _save_challenge(flow: str, challenge: bytes, user_id: str | None) -> str:
    with write_session() as session:
        session.execute(delete(PasskeyChallenge).where(PasskeyChallenge.expires_at <= now()))
        row = PasskeyChallenge(
            user_id=user_id, flow=flow, challenge=challenge, expires_at=now() + CHALLENGE_TTL_SEC
        )
        session.add(row)
        session.flush()
        return row.id


def consume_challenge(challenge_id: str, flow: str, user_id: str | None) -> bytes:
    """Mark the challenge used and return it. One UPDATE decides, so it can only be used once."""
    with write_session() as session:
        challenge = session.scalar(
            update(PasskeyChallenge)
            .where(
                PasskeyChallenge.id == challenge_id,
                PasskeyChallenge.flow == flow,
                PasskeyChallenge.user_id.is_(user_id),
                PasskeyChallenge.consumed_at.is_(None),
                PasskeyChallenge.expires_at > now(),
            )
            .values(consumed_at=now())
            .returning(PasskeyChallenge.challenge)
        )
    if challenge is None:
        raise LucidError(400, "challenge_used", "That passkey request expired. Try again.")
    return challenge


@router.post("/passkey/register/options")
def passkey_register_options(principal: BrowserSession) -> PasskeyOptions:
    user = principal.user
    with read_session() as session:
        known = session.scalars(
            select(Passkey.credential_id).where(Passkey.user_id == user.id)
        ).all()
    options = generate_registration_options(
        rp_id=get_settings().webauthn_rp_id,
        rp_name=APP_NAME,
        user_id=user.id.encode(),
        user_name=user.email,
        exclude_credentials=[PublicKeyCredentialDescriptor(base64url_to_bytes(c)) for c in known],
        # Sign-in never asks for an email, so the passkey itself must know the account.
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
    )
    return PasskeyOptions(
        challenge_id=_save_challenge("register", options.challenge, user.id),
        public_key=json.loads(options_to_json(options)),
    )


@router.post("/passkey/register/verify", status_code=201)
def passkey_register_verify(body: PasskeyAnswer, principal: BrowserSession) -> PasskeyOut:
    settings = get_settings()
    challenge = consume_challenge(body.challenge_id, "register", principal.user.id)
    try:
        verified = verify_registration_response(
            credential=body.credential,
            expected_challenge=challenge,
            expected_rp_id=settings.webauthn_rp_id,
            expected_origin=settings.origins,
            require_user_verification=True,
        )
    except WebAuthnException as error:
        raise LucidError(400, "passkey_rejected", "That passkey could not be verified.") from error
    credential_id = bytes_to_base64url(verified.credential_id)
    with write_session() as session:
        if session.scalar(select(Passkey).where(Passkey.credential_id == credential_id)):
            raise LucidError(409, "passkey_exists", "That passkey is already added.")
        row = Passkey(
            user_id=principal.user.id,
            credential_id=credential_id,
            public_key=verified.credential_public_key,
            sign_count=verified.sign_count,
            label=body.label,
        )
        session.add(row)
    return PasskeyOut.model_validate(row, from_attributes=True)


@router.post("/passkey/login/options")
def passkey_login_options(request: Request) -> PasskeyOptions:
    check_origin(request)
    check_rate_limit(f"{_client_ip(request)}|passkey")
    options = generate_authentication_options(
        rp_id=get_settings().webauthn_rp_id, user_verification=UserVerificationRequirement.REQUIRED
    )
    return PasskeyOptions(
        challenge_id=_save_challenge("login", options.challenge, None),
        public_key=json.loads(options_to_json(options)),
    )


@router.post("/passkey/login/verify")
def passkey_login_verify(body: PasskeyAnswer, request: Request, response: Response) -> SessionOut:
    check_origin(request)
    settings = get_settings()
    challenge = consume_challenge(body.challenge_id, "login", None)
    rejected = LucidError(400, "passkey_rejected", "That passkey isn't recognised here.")
    with read_session() as session:
        passkey = session.scalar(
            select(Passkey).where(Passkey.credential_id == str(body.credential.get("id")))
        )
        if passkey is None:
            raise rejected
        user = session.get_one(User, passkey.user_id)
    try:
        verified = verify_authentication_response(
            credential=body.credential,
            expected_challenge=challenge,
            expected_rp_id=settings.webauthn_rp_id,
            expected_origin=settings.origins,
            credential_public_key=passkey.public_key,
            credential_current_sign_count=passkey.sign_count,
            require_user_verification=True,
        )
    except WebAuthnException as error:
        raise rejected from error
    with write_session() as session:
        session.execute(
            update(Passkey)
            .where(Passkey.id == passkey.id)
            .values(sign_count=verified.new_sign_count, last_used_at=now())
        )
    clear_rate_limit(f"{_client_ip(request)}|passkey")
    return _signed_in(user, response)


@router.get("/passkeys")
def list_passkeys(principal: BrowserSession) -> list[PasskeyOut]:
    with read_session() as session:
        rows = session.scalars(
            select(Passkey).where(Passkey.user_id == principal.user.id).order_by(Passkey.created_at)
        ).all()
    return [PasskeyOut.model_validate(row, from_attributes=True) for row in rows]


@router.delete("/passkeys/{passkey_id}", status_code=204)
def delete_passkey(passkey_id: str, principal: BrowserSession) -> None:
    with write_session() as session:
        gone = session.execute(
            delete(Passkey).where(Passkey.id == passkey_id, Passkey.user_id == principal.user.id)
        )
    if not gone.rowcount:
        raise not_found("Passkey")


# Personal access tokens -------------------------------------------------------------------------


@router.get("/tokens")
def list_tokens(principal: BrowserSession) -> list[TokenOut]:
    with read_session() as session:
        rows = session.scalars(
            select(ApiToken)
            .where(ApiToken.user_id == principal.user.id, ApiToken.revoked_at.is_(None))
            .order_by(ApiToken.created_at.desc())
        ).all()
    return [TokenOut.model_validate(row, from_attributes=True) for row in rows]


@router.post("/tokens", status_code=201)
def create_token(body: TokenIn, principal: BrowserSession) -> NewTokenOut:
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    with write_session() as session:
        row = ApiToken(
            user_id=principal.user.id,
            name=body.name,
            prefix=token[: len(TOKEN_PREFIX) + 4],
            token_hash=sha256(token),
            scopes=sorted(set(body.scopes)),
            expires_at=now() + body.expires_in_days * 86400,
        )
        session.add(row)
    return NewTokenOut(
        **TokenOut.model_validate(row, from_attributes=True).model_dump(), token=token
    )


@router.delete("/tokens/{token_id}", status_code=204)
def revoke_token(token_id: str, principal: BrowserSession) -> None:
    with write_session() as session:
        revoked = session.execute(
            update(ApiToken)
            .where(ApiToken.id == token_id, ApiToken.user_id == principal.user.id)
            .values(revoked_at=now())
        )
    if not revoked.rowcount:
        raise not_found("Access token")
