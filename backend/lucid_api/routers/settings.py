"""Provider keys, models and spending."""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from lucid_api.schemas import Lang
from lucid_api.security import BrowserSession, CurrentUser
from lucid_core import budget, cache, llm
from lucid_core.config import PROVIDER_ENV, get_settings
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError, not_found
from lucid_core.keys import save_key
from lucid_core.models import ProviderCredential, UserSettings
from lucid_pacing.config import PacingConfig

router = APIRouter(prefix="/api/settings", tags=["settings"])


Micro = Annotated[int, Field(ge=0, le=1_000_000_000, description="Micro-USD")]
Wish = Annotated[str, Field(max_length=600)]
Module = Literal["car", "pace", "files"]


class Limits(BaseModel):
    confirm_micro_usd: Micro
    per_job_micro_usd: Micro
    monthly_micro_usd: Micro


class Prompts(BaseModel):
    """What to keep in mind when writing each text. Added to Lucid's own instructions."""

    summary: Wish = ""
    insights: Wish = ""
    comments: Wish = ""


class PinnedEpisode(BaseModel):
    id: str
    title: str
    native_lang: Lang | None
    size_bytes: int


class StorageOut(BaseModel):
    used_bytes: int = Field(description="By everyone on this server. The rest counts your files")
    max_bytes: int
    upload_bytes: int
    pinned_bytes: int
    evictable_bytes: int
    disk_free_bytes: int
    disk_floor_bytes: int
    pinned_warn: bool = Field(description="Files Lucid may not delete fill most of the space")
    artifact_count: int
    upload_count: int
    pinned_count: int
    pinned: list[PinnedEpisode]


class SettingsOut(BaseModel):
    deployment_mode: Literal["local", "hosted"]
    default_model: str
    ollama_url: str | None
    voice_provider: str | None
    spent_micro_usd: int
    cap_micro_usd: int
    confirm_above_micro_usd: int
    pacing: PacingConfig
    prompts: Prompts
    limits: Limits
    ceilings: Limits | None = Field(
        description="The most this server allows. Null on a server you run yourself."
    )
    modules: dict[str, bool]


class SettingsIn(BaseModel):
    pacing: PacingConfig | None = None
    prompts: Prompts | None = None
    limits: Limits | None = None
    modules: dict[Module, bool] | None = None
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
        allowed = budget.limits(session, user.id)
    return SettingsOut(
        deployment_mode=settings.deployment_mode,
        default_model=(row.default_model if row else None) or settings.default_model,
        ollama_url=row.ollama_url if row else None,
        voice_provider=row.voice_provider if row else None,
        spent_micro_usd=spent,
        cap_micro_usd=allowed.monthly_micro_usd,
        confirm_above_micro_usd=allowed.confirm_micro_usd,
        pacing=PacingConfig(**((row.pacing if row else None) or {})),
        prompts=Prompts(**((row.prompts if row else None) or {})),
        limits=Limits(**asdict(allowed)),
        ceilings=Limits(**asdict(budget.ceilings())) if settings.hosted else None,
        modules=(row.modules if row else None) or {},
    )


@router.patch("")
def update_settings(body: SettingsIn, user: CurrentUser) -> SettingsOut:
    changes = body.model_dump(exclude_unset=True)
    if body.default_model:
        llm.find_model(body.default_model)
    if body.ollama_url:
        llm.check_local_url(body.ollama_url)
    if body.limits and get_settings().hosted:
        for name, most in asdict(budget.ceilings()).items():
            if getattr(body.limits, name) > most:
                raise LucidError(
                    422, "over_ceiling", f"This server allows at most {budget.usd(most)} there."
                )
    with write_session() as session:
        row = session.get(UserSettings, user.id)
        if row is None:
            row = UserSettings(user_id=user.id)
            session.add(row)
        for name, value in changes.items():
            setattr(row, name, value or None)
    return read_settings(user)


@router.get("/storage")
def read_storage(user: CurrentUser) -> StorageOut:
    with read_session() as session:
        return StorageOut(**cache.stats(session, user.id))


@router.post("/storage/purge")
def purge_storage(principal: BrowserSession) -> StorageOut:
    """Delete your files that can be fetched or rendered again. Uploads and pinned episodes stay."""
    cache.purge(principal.user.id)
    return read_storage(principal.user)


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
