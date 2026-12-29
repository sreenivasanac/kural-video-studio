"""Provider keys, models and spending."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from lucid_api.security import BrowserSession, CurrentUser
from lucid_core import budget, llm
from lucid_core.config import PROVIDER_ENV, get_settings
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError, not_found
from lucid_core.keys import save_key
from lucid_core.models import ProviderCredential, UserSettings

router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingsOut(BaseModel):
    deployment_mode: Literal["local", "hosted"]
    default_model: str
    ollama_url: str | None
    voice_provider: str | None
    spent_micro_usd: int
    cap_micro_usd: int
    confirm_above_micro_usd: int


class SettingsIn(BaseModel):
    default_model: str | None = None
    ollama_url: str | None = Field(None, max_length=200)
    voice_provider: (
        Literal["fish:s3-pro", "sarvam:bulbul:v4-flash", "sarvam:bulbul:v3", "sarvam:dub"] | None
    ) = None


class ProviderOut(BaseModel):
    provider: str
    source: Literal["saved", "server", "none"]
    key_hint: str | None


class KeyIn(BaseModel):
    key: str = Field(min_length=8, max_length=500, pattern=r"^\S+$")


class ModelOut(BaseModel):
    id: str
    provider: str
    label: str
    kind: Literal["api", "local", "cli", "signin", "voice"]
    available: bool
    reason: str | None
    price: tuple[float, float] | None = Field(
        None, description="USD per million tokens, in and out"
    )
    primary: bool | None = Field(None, description="Voices only: a main choice for Accent Dub")
    has_key: bool | None = None


@router.get("")
def read_settings(user: CurrentUser) -> SettingsOut:
    settings = get_settings()
    with read_session() as session:
        row = session.get(UserSettings, user.id)
        spent = budget.month_spend(session, user.id)
    return SettingsOut(
        deployment_mode=settings.deployment_mode,
        default_model=(row.default_model if row else None) or settings.default_model,
        ollama_url=row.ollama_url if row else None,
        voice_provider=row.voice_provider if row else None,
        spent_micro_usd=spent,
        cap_micro_usd=settings.monthly_cost_cap_micro_usd,
        confirm_above_micro_usd=settings.confirm_cost_threshold_micro_usd,
    )


@router.patch("")
def update_settings(body: SettingsIn, user: CurrentUser) -> SettingsOut:
    changes = body.model_dump(exclude_unset=True)
    if body.default_model:
        llm.find_model(body.default_model)
    if body.ollama_url:
        llm.check_local_url(body.ollama_url)
    with write_session() as session:
        row = session.get(UserSettings, user.id)
        if row is None:
            row = UserSettings(user_id=user.id)
            session.add(row)
        for name, value in changes.items():
            setattr(row, name, value or None)
    return read_settings(user)


@router.get("/providers")
def list_providers(user: CurrentUser) -> list[ProviderOut]:
    with read_session() as session:
        saved = dict(
            session.execute(
                select(ProviderCredential.provider, ProviderCredential.key_hint).where(
                    ProviderCredential.user_id == user.id
                )
            ).all()
        )
    server = get_settings().provider_keys
    return [
        ProviderOut(
            provider=p,
            source="saved" if p in saved else "server" if server.get(p) else "none",
            key_hint=saved.get(p),
        )
        for p in PROVIDER_ENV
    ]


@router.put("/providers/{provider}")
def set_provider_key(provider: str, body: KeyIn, principal: BrowserSession) -> ProviderOut:
    if provider not in PROVIDER_ENV:
        raise LucidError(404, "not_found", "Lucid doesn't use that provider.")
    hint = save_key(principal.user.id, provider, body.key)
    return ProviderOut(provider=provider, source="saved", key_hint=hint)


@router.delete("/providers/{provider}", status_code=204)
def delete_provider_key(provider: str, principal: BrowserSession) -> None:
    with write_session() as session:
        gone = session.execute(
            delete(ProviderCredential).where(
                ProviderCredential.user_id == principal.user.id,
                ProviderCredential.provider == provider,
            )
        )
    if not gone.rowcount:
        raise not_found("Saved key")


@router.get("/models")
def list_models(user: CurrentUser) -> list[ModelOut]:
    return [ModelOut(**entry) for entry in llm.list_models(user.id)]
