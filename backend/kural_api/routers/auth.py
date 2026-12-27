"""Authentication, Personal Access Token (PAT), and WebAuthn Passkey router."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from webauthn import (
    base64url_to_bytes,
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from kural_api.deps import (
    SESSION_COOKIE_NAME,
    get_app_settings,
    get_current_user,
    get_db_session,
    hash_secret_token,
    mint_pat_token,
    mint_rss_token,
    mint_session_token,
    require_scope,
    session_expiry_utc,
    verify_password,
)
from kural_api.schemas import (
    APITokenResponse,
    CreateAPITokenRequest,
    CreatedAPITokenResponse,
    LoginRequest,
    LoginResponse,
    PasskeyLoginOptionsRequest,
    PasskeyLoginVerifyRequest,
    PasskeyOptionsResponse,
    PasskeyRegisterOptionsRequest,
    PasskeyRegisterVerifyRequest,
    PasskeyResponse,
    RotateRSSTokenResponse,
    UserResponse,
)
from kural_core.config import AppSettings
from kural_core.models import APIToken, Session, User, WebAuthnChallenge, WebAuthnCredential

router = APIRouter(prefix="/api/auth", tags=["auth"])
CHALLENGE_TTL_MINUTES = 5


def _user_dto(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_admin=user.is_admin,
        has_rss_token=bool(user.rss_token_hash),
        created_at=user.created_at,
    )


def _passkey_dto(row: WebAuthnCredential) -> PasskeyResponse:
    return PasskeyResponse(
        id=row.id,
        credential_id=row.credential_id,
        label=row.label,
        transports=list(row.transports_json or []),
        last_used_at=row.last_used_at,
        created_at=row.created_at,
    )


def _parse_transports(raw: list[str] | None) -> list[AuthenticatorTransport] | None:
    if not raw:
        return None
    parsed: list[AuthenticatorTransport] = []
    for item in raw:
        try:
            parsed.append(AuthenticatorTransport(item))
        except ValueError:
            continue
    return parsed or None


async def _create_session_and_cookie(
    session: AsyncSession,
    response: Response,
    settings: AppSettings,
    user: User,
    device_label: str | None,
) -> LoginResponse:
    raw_token, token_hash = mint_session_token()
    expires_at = session_expiry_utc(days=14)
    db_sess = Session(
        user_id=user.id,
        token_hash=token_hash,
        device_label=device_label,
        expires_at=expires_at,
    )
    session.add(db_sess)
    await session.commit()

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        httponly=True,
        secure=not settings.kural_dev_mode,
        samesite="lax",
        max_age=14 * 24 * 3600,
        path="/",
    )
    return LoginResponse(user=_user_dto(user), expires_at=expires_at)


async def _purge_expired_challenges(session: AsyncSession, now: datetime) -> None:
    await session.execute(
        delete(WebAuthnChallenge).where(WebAuthnChallenge.expires_at < now)
    )


@router.post("/login", response_model=LoginResponse)
async def login(
    payload: LoginRequest,
    response: Response,
    session: AsyncSession = Depends(get_db_session),
    settings: AppSettings = Depends(get_app_settings),
) -> LoginResponse:
    user = await session.scalar(select(User).where(User.email == payload.email.strip().lower()))
    if user is None or not verify_password(user.password_hash, payload.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password."
        )
    return await _create_session_and_cookie(
        session, response, settings, user, payload.device_label
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    raw_cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if raw_cookie:
        sess_hash = hash_secret_token(raw_cookie)
        db_sess = await session.scalar(select(Session).where(Session.token_hash == sess_hash))
        if db_sess is not None:
            await session.delete(db_sess)
            await session.commit()
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")


@router.get("/me", response_model=UserResponse)
async def get_me(user: User = Depends(require_scope("read"))) -> UserResponse:
    return _user_dto(user)


# ---------------------------------------------------------------------------
# Personal Access Tokens (PAT)
# ---------------------------------------------------------------------------


@router.get("/tokens", response_model=list[APITokenResponse])
async def list_api_tokens(
    user: User = Depends(require_scope("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> list[APITokenResponse]:
    rows = list(
        (
            await session.scalars(
                select(APIToken)
                .where(APIToken.user_id == user.id)
                .order_by(APIToken.created_at.desc())
            )
        ).all()
    )
    return [
        APITokenResponse(
            id=r.id,
            name=r.name,
            prefix=r.prefix,
            scopes=list(r.scopes_json or []),
            last_used_at=r.last_used_at,
            expires_at=r.expires_at,
            revoked_at=r.revoked_at,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post("/tokens", response_model=CreatedAPITokenResponse, status_code=status.HTTP_201_CREATED)
async def create_api_token(
    payload: CreateAPITokenRequest,
    user: User = Depends(require_scope("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> CreatedAPITokenResponse:
    plaintext, prefix, token_hash = mint_pat_token()
    expires_at = (
        datetime.now(UTC) + timedelta(days=payload.expires_in_days)
        if payload.expires_in_days is not None
        else None
    )
    row = APIToken(
        user_id=user.id,
        name=payload.name,
        prefix=prefix,
        token_hash=token_hash,
        scopes_json=payload.scopes,
        expires_at=expires_at,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return CreatedAPITokenResponse(
        id=row.id,
        name=row.name,
        prefix=row.prefix,
        scopes=list(row.scopes_json or []),
        last_used_at=row.last_used_at,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
        created_at=row.created_at,
        plaintext_token=plaintext,
    )


@router.delete("/tokens/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_api_token(
    token_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    # Allow full cookie sessions, admin/wildcard PATs, or a PAT revoking itself.
    scopes: set[str] | None = getattr(request.state, "auth_scopes", None)
    auth_token_id: str | None = getattr(request.state, "auth_token_id", None)
    is_admin = scopes is None or "admin" in scopes or "*" in scopes
    is_self = auth_token_id == token_id
    if not is_admin and not is_self:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="API token missing required scope(s): admin.",
        )

    row = await session.get(APIToken, token_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API token not found.")
    row.revoked_at = datetime.now(UTC)
    await session.commit()


@router.post("/rss-token/rotate", response_model=RotateRSSTokenResponse)
async def rotate_rss_token(
    user: User = Depends(require_scope("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> RotateRSSTokenResponse:
    raw, token_hash = mint_rss_token()
    user.rss_token_hash = token_hash
    await session.commit()
    return RotateRSSTokenResponse(rss_token=raw, feed_url=f"/rss/{raw}/feed.xml")


# ---------------------------------------------------------------------------
# WebAuthn Passkeys (Touch ID / Face ID / Security Keys)
# ---------------------------------------------------------------------------


@router.get("/passkeys", response_model=list[PasskeyResponse])
async def list_passkeys(
    user: User = Depends(require_scope("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> list[PasskeyResponse]:
    rows = list(
        (
            await session.scalars(
                select(WebAuthnCredential)
                .where(WebAuthnCredential.user_id == user.id)
                .order_by(WebAuthnCredential.created_at.desc())
            )
        ).all()
    )
    return [_passkey_dto(r) for r in rows]


@router.delete("/passkeys/{passkey_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_passkey(
    passkey_id: str,
    user: User = Depends(require_scope("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    row = await session.get(WebAuthnCredential, passkey_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Passkey not found.")
    await session.delete(row)
    await session.commit()


@router.post("/passkeys/register/options", response_model=PasskeyOptionsResponse)
async def passkey_register_options(
    payload: PasskeyRegisterOptionsRequest,
    user: User = Depends(require_scope("admin")),
    session: AsyncSession = Depends(get_db_session),
    settings: AppSettings = Depends(get_app_settings),
) -> PasskeyOptionsResponse:
    _ = payload
    now = datetime.now(UTC)
    await _purge_expired_challenges(session, now)

    existing = list(
        (
            await session.scalars(
                select(WebAuthnCredential).where(WebAuthnCredential.user_id == user.id)
            )
        ).all()
    )
    exclude_creds = [
        PublicKeyCredentialDescriptor(
            id=base64url_to_bytes(c.credential_id),
            transports=_parse_transports(c.transports_json),
        )
        for c in existing
    ]

    options = generate_registration_options(
        rp_id=settings.kural_rp_id,
        rp_name=settings.kural_rp_name,
        user_id=user.id.encode("utf-8"),
        user_name=user.email,
        user_display_name=user.display_name,
        exclude_credentials=exclude_creds or None,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.PREFERRED,
        ),
    )

    ch = WebAuthnChallenge(
        user_id=user.id,
        flow="register",
        challenge_b64=bytes_to_base64url(options.challenge),
        expires_at=now + timedelta(minutes=CHALLENGE_TTL_MINUTES),
    )
    session.add(ch)
    await session.commit()
    await session.refresh(ch)
    return PasskeyOptionsResponse(
        challenge_id=ch.id,
        public_key=json.loads(options_to_json(options)),
    )


@router.post(
    "/passkeys/register/verify",
    response_model=PasskeyResponse,
    status_code=status.HTTP_201_CREATED,
)
async def passkey_register_verify(
    payload: PasskeyRegisterVerifyRequest,
    user: User = Depends(require_scope("admin")),
    session: AsyncSession = Depends(get_db_session),
    settings: AppSettings = Depends(get_app_settings),
) -> PasskeyResponse:
    now = datetime.now(UTC)
    ch = await session.get(WebAuthnChallenge, payload.challenge_id)
    if ch is None or ch.user_id != user.id or ch.flow != "register":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Registration challenge expired, invalid, or already used.",
        )

    consumed = await session.execute(
        update(WebAuthnChallenge)
        .where(
            WebAuthnChallenge.id == payload.challenge_id,
            WebAuthnChallenge.user_id == user.id,
            WebAuthnChallenge.flow == "register",
            WebAuthnChallenge.used_at.is_(None),
            WebAuthnChallenge.expires_at > now,
        )
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    )
    if consumed.rowcount != 1:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Registration challenge expired, invalid, or already used.",
        )
    await session.commit()

    try:
        verified = verify_registration_response(
            credential=payload.credential,
            expected_challenge=base64url_to_bytes(ch.challenge_b64),
            expected_rp_id=settings.kural_rp_id,
            expected_origin=settings.rp_origins_list,
            require_user_verification=False,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Passkey registration verification failed: {exc}",
        ) from exc

    cred_id_b64 = bytes_to_base64url(verified.credential_id)
    dup = await session.scalar(
        select(WebAuthnCredential).where(WebAuthnCredential.credential_id == cred_id_b64)
    )
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This passkey is already registered.",
        )

    raw_response = payload.credential.get("response") or {}
    transports = (
        [str(t) for t in raw_response.get("transports", []) if isinstance(t, str)]
        if isinstance(raw_response, dict)
        else []
    )
    row = WebAuthnCredential(
        user_id=user.id,
        credential_id=cred_id_b64,
        public_key=bytes_to_base64url(verified.credential_public_key),
        sign_count=int(verified.sign_count),
        label=payload.label.strip() or "Passkey",
        transports_json=transports,
        aaguid=str(verified.aaguid) if getattr(verified, "aaguid", None) else None,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _passkey_dto(row)


@router.post("/passkeys/login/options", response_model=PasskeyOptionsResponse)
async def passkey_login_options(
    payload: PasskeyLoginOptionsRequest,
    session: AsyncSession = Depends(get_db_session),
    settings: AppSettings = Depends(get_app_settings),
) -> PasskeyOptionsResponse:
    now = datetime.now(UTC)
    await _purge_expired_challenges(session, now)

    user: User | None = None
    allow_creds: list[PublicKeyCredentialDescriptor] | None = None
    if payload.email and payload.email.strip():
        user = await session.scalar(
            select(User).where(User.email == payload.email.strip().lower())
        )
        if user is not None:
            creds = list(
                (
                    await session.scalars(
                        select(WebAuthnCredential).where(WebAuthnCredential.user_id == user.id)
                    )
                ).all()
            )
            if creds:
                allow_creds = [
                    PublicKeyCredentialDescriptor(
                        id=base64url_to_bytes(c.credential_id),
                        transports=_parse_transports(c.transports_json),
                    )
                    for c in creds
                ]

    options = generate_authentication_options(
        rp_id=settings.kural_rp_id,
        allow_credentials=allow_creds,
        user_verification=UserVerificationRequirement.PREFERRED,
    )
    ch = WebAuthnChallenge(
        user_id=user.id if user is not None else None,
        flow="authenticate",
        challenge_b64=bytes_to_base64url(options.challenge),
        expires_at=now + timedelta(minutes=CHALLENGE_TTL_MINUTES),
    )
    session.add(ch)
    await session.commit()
    await session.refresh(ch)
    return PasskeyOptionsResponse(
        challenge_id=ch.id,
        public_key=json.loads(options_to_json(options)),
    )


@router.post("/passkeys/login/verify", response_model=LoginResponse)
async def passkey_login_verify(
    payload: PasskeyLoginVerifyRequest,
    response: Response,
    session: AsyncSession = Depends(get_db_session),
    settings: AppSettings = Depends(get_app_settings),
) -> LoginResponse:
    now = datetime.now(UTC)
    ch = await session.get(WebAuthnChallenge, payload.challenge_id)
    if ch is None or ch.flow != "authenticate":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Authentication challenge expired, invalid, or already used.",
        )

    consumed = await session.execute(
        update(WebAuthnChallenge)
        .where(
            WebAuthnChallenge.id == payload.challenge_id,
            WebAuthnChallenge.flow == "authenticate",
            WebAuthnChallenge.used_at.is_(None),
            WebAuthnChallenge.expires_at > now,
        )
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    )
    if consumed.rowcount != 1:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Authentication challenge expired, invalid, or already used.",
        )
    await session.commit()

    cred_id = payload.credential.get("id") or payload.credential.get("rawId")
    if not isinstance(cred_id, str) or not cred_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing credential identifier.",
        )

    cred = await session.scalar(
        select(WebAuthnCredential).where(WebAuthnCredential.credential_id == cred_id)
    )
    if cred is None or (ch.user_id is not None and cred.user_id != ch.user_id):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No matching passkey is registered for this account.",
        )
    user = await session.get(User, cred.user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Passkey owner not found.",
        )

    try:
        verified = verify_authentication_response(
            credential=payload.credential,
            expected_challenge=base64url_to_bytes(ch.challenge_b64),
            expected_rp_id=settings.kural_rp_id,
            expected_origin=settings.rp_origins_list,
            credential_public_key=base64url_to_bytes(cred.public_key),
            credential_current_sign_count=cred.sign_count,
            require_user_verification=False,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Passkey verification failed: {exc}",
        ) from exc

    new_count = int(verified.new_sign_count)
    # Enforce monotonic sign_count atomically so concurrent logins never lower clone-detection state.
    if new_count == 0 and cred.sign_count == 0:
        counter_stmt = (
            update(WebAuthnCredential)
            .where(WebAuthnCredential.id == cred.id, WebAuthnCredential.sign_count == 0)
            .values(last_used_at=now)
            .execution_options(synchronize_session=False)
        )
    else:
        counter_stmt = (
            update(WebAuthnCredential)
            .where(WebAuthnCredential.id == cred.id, WebAuthnCredential.sign_count < new_count)
            .values(sign_count=new_count, last_used_at=now)
            .execution_options(synchronize_session=False)
        )
    counter_res = await session.execute(counter_stmt)
    if counter_res.rowcount != 1:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Passkey sign counter is stale due to a concurrent sign-in; retry.",
        )
    await session.commit()
    return await _create_session_and_cookie(
        session, response, settings, user, payload.device_label
    )
