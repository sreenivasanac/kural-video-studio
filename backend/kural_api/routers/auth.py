"""Authentication & Personal Access Token (PAT) CRUD router."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from kural_api.deps import (
    SESSION_COOKIE_NAME,
    get_app_settings,
    get_current_user,
    get_db_session,
    hash_secret_token,
    mint_pat_token,
    mint_rss_token,
    mint_session_token,
    session_expiry_utc,
    verify_password,
)
from kural_api.schemas import (
    APITokenResponse,
    CreateAPITokenRequest,
    CreatedAPITokenResponse,
    LoginRequest,
    LoginResponse,
    RotateRSSTokenResponse,
    UserResponse,
)
from kural_core.config import AppSettings
from kural_core.models import APIToken, Session, User

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _user_dto(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_admin=user.is_admin,
        has_rss_token=bool(user.rss_token_hash),
        created_at=user.created_at,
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

    raw_token, token_hash = mint_session_token()
    expires_at = session_expiry_utc(days=14)
    db_sess = Session(
        user_id=user.id,
        token_hash=token_hash,
        device_label=payload.device_label,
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
async def get_me(user: User = Depends(get_current_user)) -> UserResponse:
    return _user_dto(user)


@router.get("/tokens", response_model=list[APITokenResponse])
async def list_api_tokens(
    user: User = Depends(get_current_user),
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
    user: User = Depends(get_current_user),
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
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    row = await session.get(APIToken, token_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API token not found.")
    row.revoked_at = datetime.now(UTC)
    await session.commit()


@router.post("/rss-token/rotate", response_model=RotateRSSTokenResponse)
async def rotate_rss_token(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> RotateRSSTokenResponse:
    raw, token_hash = mint_rss_token()
    user.rss_token_hash = token_hash
    await session.commit()
    return RotateRSSTokenResponse(rss_token=raw, feed_url=f"/rss/{raw}/feed.xml")
