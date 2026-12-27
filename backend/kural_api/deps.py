"""Shared FastAPI dependencies, auth helpers, and SQLAlchemy port adapters for ``kural_voice``."""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import AsyncIterator, Callable, Coroutine
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kural_core.asr import (
    ASRRouter,
    CaptionsASRAdapter,
    GeminiASRAdapter,
    IndicConformerAdapter,
    KaptureV3Adapter,
    SarvamSaarasV4Adapter,
    ShrutiAdapter,
)
from kural_core.budget import BudgetGuard
from kural_core.config import AppSettings
from kural_core.contracts import (
    ComputeAndBudgetConfig,
    CostCategory,
    MediaRef,
    TranscriptContract,
    TranscriptSegmentContract,
    VoiceJobRecord,
    VoiceServiceDeps,
    WordTiming,
    usd_to_micros,
)
from kural_core.llm import (
    AnthropicBYOKAdapter,
    AppleFMAdapter,
    ClaudeCLIAdapter,
    GeminiBYOKAdapter,
    LLMRouter,
    LMStudioAdapter,
    OllamaAdapter,
    OpenAIBYOKAdapter,
    OpenAISIWCAdapter,
    OpenRouterBYOKAdapter,
)
from kural_core.models import (
    APIToken,
    CostLedger,
    GlobalSettings,
    RenderJob,
    Session,
    Transcript,
    TranscriptSegment,
    User,
    Video,
    VoiceJob,
)

SESSION_COOKIE_NAME = "kural_session"
DEV_DEFAULT_SECRET_KEY = "kural-dev-secret-change-in-production"
DEV_DEFAULT_PASSWORD = "kural-dev-password"
DEV_DEFAULT_RSS_TOKEN = "kural-dev-rss-token"
VALID_PAT_SCOPES: frozenset[str] = frozenset({"read", "ingest", "pace", "voice", "admin"})

password_hasher = PasswordHasher()


def validate_production_settings(settings: AppSettings) -> None:
    """Fail fast when running outside dev mode with a placeholder or weak secret key."""
    if settings.kural_dev_mode:
        return
    secret = settings.kural_secret_key.strip()
    if secret == DEV_DEFAULT_SECRET_KEY or len(secret) < 32:
        raise RuntimeError(
            "Production mode (KURAL_DEV_MODE=false) requires KURAL_SECRET_KEY "
            "to be a non-default secret at least 32 characters long."
        )


def hash_secret_token(raw_token: str) -> str:
    """SHA-256 hex digest used for sessions, PATs, and RSS secret tokens."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return bool(password_hasher.verify(password_hash, password))
    except VerifyMismatchError:
        return False
    except Exception:  # noqa: BLE001
        return False


def mint_pat_token() -> tuple[str, str, str]:
    """Return ``(plaintext_token, prefix, sha256_hash)`` for Personal Access Tokens."""
    raw = f"kural_pat_{secrets.token_urlsafe(32)}"
    return raw, raw[:18], hash_secret_token(raw)


def mint_session_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, hash_secret_token(raw)


def mint_rss_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, hash_secret_token(raw)


async def bootstrap_owner_user(session: AsyncSession, settings: AppSettings) -> User | None:
    """Ensure the single-owner account exists when dev mode or admin credentials are configured."""
    existing = await session.scalar(select(User).where(User.email == settings.kural_admin_email))
    if existing is not None:
        return existing

    if settings.kural_admin_password_hash:
        pw_hash = settings.kural_admin_password_hash
        rss_hash = None
    elif settings.kural_dev_mode:
        pw_hash = hash_password(DEV_DEFAULT_PASSWORD)
        rss_hash = hash_secret_token(DEV_DEFAULT_RSS_TOKEN)
    else:
        return None

    user = User(
        email=settings.kural_admin_email,
        password_hash=pw_hash,
        display_name="Owner",
        rss_token_hash=rss_hash,
        is_admin=True,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


def build_llm_router(settings: AppSettings) -> LLMRouter:
    """Construct the strictly ToS-safe ``LLMRouter`` from environment settings."""
    router = LLMRouter()
    router.register("openai_byok", OpenAIBYOKAdapter(settings.openai_api_key))
    router.register("anthropic_byok", AnthropicBYOKAdapter(settings.anthropic_api_key))
    router.register("gemini_byok", GeminiBYOKAdapter(settings.gemini_api_key))
    router.register("openrouter_byok", OpenRouterBYOKAdapter(settings.openrouter_api_key))
    router.register("openai_siwc", OpenAISIWCAdapter(""))
    router.register("claude_cli", ClaudeCLIAdapter())
    router.register("ollama", OllamaAdapter())
    router.register("lmstudio", LMStudioAdapter())
    router.register("apple_fm", AppleFMAdapter(bearer_secret=settings.kural_apple_bridge_secret))
    return router


def build_asr_router(settings: AppSettings) -> ASRRouter:
    """Construct the pluggable ``ASRRouter`` from environment settings."""
    router = ASRRouter()
    router.register(CaptionsASRAdapter())
    router.register(SarvamSaarasV4Adapter(settings.sarvam_api_key))
    router.register(GeminiASRAdapter(settings.gemini_api_key, model="gemini-3.5-flash"))
    router.register(GeminiASRAdapter(settings.gemini_api_key, model="gemini-3-pro"))
    router.register(IndicConformerAdapter())
    router.register(ShrutiAdapter())
    router.register(KaptureV3Adapter(settings.kapture_api_key))
    return router


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    session_factory: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    async with session_factory() as session:
        yield session


def get_app_settings(request: Request) -> AppSettings:
    return request.app.state.settings


async def get_current_user(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> User:
    """Authenticate via ``Authorization: Bearer kural_pat_...`` or HttpOnly ``kural_session`` cookie."""
    now = datetime.now(UTC)

    # 1. Personal Access Token (Chrome/Comet MV3 extension & CLI)
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        raw_pat = auth_header[7:].strip()
        token_hash = hash_secret_token(raw_pat)
        pat = await session.scalar(select(APIToken).where(APIToken.token_hash == token_hash))
        if pat is None or pat.revoked_at is not None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or revoked API token.")
        if pat.expires_at is not None:
            exp = pat.expires_at if pat.expires_at.tzinfo else pat.expires_at.replace(tzinfo=UTC)
            if now > exp:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API token expired.")
        user = await session.get(User, pat.user_id)
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token owner not found.")
        pat.last_used_at = now
        await session.commit()
        request.state.auth_method = "pat"
        request.state.auth_scopes = set(pat.scopes_json or [])
        request.state.auth_token_id = pat.id
        return user

    # 2. HttpOnly Session Cookie (Web PWA)
    raw_cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if raw_cookie:
        sess_hash = hash_secret_token(raw_cookie)
        db_sess = await session.scalar(select(Session).where(Session.token_hash == sess_hash))
        if db_sess is not None:
            exp = db_sess.expires_at if db_sess.expires_at.tzinfo else db_sess.expires_at.replace(tzinfo=UTC)
            if now <= exp:
                user = await session.get(User, db_sess.user_id)
                if user is not None:
                    request.state.auth_method = "session"
                    request.state.auth_scopes = None
                    request.state.auth_token_id = None
                    return user

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required. Sign in via /api/auth/login or supply a Bearer PAT.",
    )


def require_scope(*required: str) -> Callable[..., Coroutine[Any, Any, User]]:
    """Enforce PAT scopes while allowing full HttpOnly cookie sessions and admin/wildcard PATs."""

    async def _dependency(
        request: Request,
        user: User = Depends(get_current_user),
    ) -> User:
        scopes: set[str] | None = getattr(request.state, "auth_scopes", None)
        if scopes is None or "admin" in scopes or "*" in scopes:
            return user
        missing = [scope for scope in required if scope not in scopes]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"API token missing required scope(s): {', '.join(missing)}.",
            )
        return user

    return _dependency


# ---------------------------------------------------------------------------
# SQLAlchemy Port Adapters for Decoupled kural_voice Package
# ---------------------------------------------------------------------------


class SQLAlchemyCostLedgerAdapter:
    """Adapts ``BudgetGuard`` + ``cost_ledger`` table to ``kural_core.contracts.CostLedgerPort``."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._guard = BudgetGuard()

    async def check_budget(
        self,
        estimated_cost_micros: int,
        *,
        video_id: str | None = None,
        is_preview: bool = False,
    ) -> tuple[bool, str | None]:
        _ = video_id
        async with self._session_factory() as session:
            gs = await session.get(GlobalSettings, "default")
            cb_raw = (gs.settings_json or {}).get("compute_budget", {}) if gs else {}
            budget_cfg = ComputeAndBudgetConfig.model_validate(cb_raw)
            summary = await self._guard.get_spend_summary(session)
            if is_preview and estimated_cost_micros > usd_to_micros(budget_cfg.max_auto_spend_usd):
                return False, "30s preview estimate exceeds max_auto_spend_usd."
            if summary["daily_spent_micros"] + estimated_cost_micros > usd_to_micros(budget_cfg.daily_cap_usd):
                return False, "Daily budget cap would be exceeded."
            if summary["monthly_spent_micros"] + estimated_cost_micros > usd_to_micros(
                budget_cfg.monthly_budget_usd
            ):
                return False, "Monthly budget cap would be exceeded."
            return True, None

    async def record_entry(
        self,
        *,
        video_id: str | None,
        category: CostCategory,
        provider: str,
        units_consumed: float,
        unit_type: Literal["audio_sec", "tokens", "credits", "gpu_sec"],
        estimated_cost_micros: int,
        actual_cost_micros: int,
        is_preview: bool = False,
    ) -> str:
        async with self._session_factory() as session:
            entry = CostLedger(
                video_id=video_id,
                category=category,
                provider=provider,
                units_consumed=units_consumed,
                unit_type=unit_type,
                estimated_cost_micros=estimated_cost_micros,
                actual_cost_micros=actual_cost_micros,
                is_preview=is_preview,
            )
            session.add(entry)
            await session.commit()
            return entry.id

    async def reserve_entry(
        self,
        *,
        video_id: str | None,
        category: CostCategory,
        provider: str,
        units_estimated: float,
        unit_type: Literal["audio_sec", "tokens", "credits", "gpu_sec"],
        estimated_cost_micros: int,
        is_preview: bool = False,
    ) -> tuple[bool, str | None, str | None]:
        from kural_core.budget import BudgetExceededError

        async with self._session_factory() as session:
            gs = await session.get(GlobalSettings, "default")
            cb_raw = (gs.settings_json or {}).get("compute_budget", {}) if gs else {}
            budget_cfg = ComputeAndBudgetConfig.model_validate(cb_raw)
            try:
                res = await self._guard.check_and_reserve(
                    session,
                    category=category,
                    provider=provider,
                    units_estimated=units_estimated,
                    unit_type=unit_type,
                    estimated_cost_micros=estimated_cost_micros,
                    budget_config=budget_cfg,
                    video_id=video_id,
                    is_preview=is_preview,
                    explicitly_confirmed=not is_preview,
                )
                await session.commit()
                return True, res.ledger_id, None
            except BudgetExceededError as exc:
                await session.rollback()
                return False, None, str(exc)

    async def reconcile_entry(
        self,
        entry_id: str,
        *,
        actual_cost_micros: int,
        units_consumed: float | None = None,
    ) -> None:
        async with self._session_factory() as session:
            await self._guard.reconcile_actual(
                session,
                entry_id,
                actual_cost_micros=actual_cost_micros,
                units_consumed=units_consumed,
            )
            await session.commit()


class LocalDiskStorageAdapter:
    """Adapts local media cache + SQLAlchemy metadata to ``kural_core.contracts.StoragePort``."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession], media_dir: Path) -> None:
        self._session_factory = session_factory
        self._media_dir = media_dir

    async def get_media_ref(self, video_id: str) -> MediaRef | None:
        async with self._session_factory() as session:
            video = await session.get(Video, video_id)
            if video is None:
                return None
            cache = video.media_cache_json or {}
            local_path = cache.get("local_path")
            if not (local_path and Path(str(local_path)).is_file()):
                # Fall back to the most recent completed rendered artifact when source audio isn't cached.
                rendered = await session.scalar(
                    select(RenderJob)
                    .where(
                        RenderJob.video_id == video_id,
                        RenderJob.status == "completed",
                        RenderJob.output_path.is_not(None),
                    )
                    .order_by(RenderJob.completed_at.desc(), RenderJob.created_at.desc())
                )
                if rendered is not None and rendered.output_path:
                    cand = (self._media_dir / rendered.output_path).resolve()
                    if cand.is_relative_to(self._media_dir.resolve()) and cand.is_file():
                        local_path = str(cand)
            return MediaRef(
                video_id=video.id,
                local_path=str(local_path) if local_path else None,
                remote_url=video.source_url,
                duration_sec=video.duration_sec or 0,
                byte_size=cache.get("byte_size"),
                sha256=cache.get("sha256"),
                cache_host=cache.get("cache_host", "server"),
            )

    async def get_transcript(self, video_id: str) -> TranscriptContract | None:
        async with self._session_factory() as session:
            trn = await session.scalar(
                select(Transcript)
                .where(Transcript.video_id == video_id, Transcript.is_active.is_(True))
                .order_by(Transcript.created_at.desc())
            )
            if trn is None:
                return None
            segs = list(
                (
                    await session.scalars(
                        select(TranscriptSegment)
                        .where(TranscriptSegment.transcript_id == trn.id)
                        .order_by(TranscriptSegment.seq.asc())
                    )
                ).all()
            )
            return TranscriptContract(
                id=trn.id,
                video_id=trn.video_id,
                provider=trn.provider,
                mode=trn.mode,  # type: ignore[arg-type]
                language_code=trn.language_code,
                timestamp_granularity=trn.timestamp_granularity,  # type: ignore[arg-type]
                diarized=trn.diarized,
                segments=[
                    TranscriptSegmentContract(
                        id=s.id,
                        seq=s.seq,
                        start_ms=s.start_ms,
                        end_ms=s.end_ms,
                        speaker=s.speaker,
                        text_codemix=s.text_codemix,
                        text_native=s.text_native,
                        text_translit=s.text_translit,
                        text_english=s.text_english,
                        words=[WordTiming.model_validate(w) for w in s.words_json] if s.words_json else None,
                        avg_confidence=s.avg_confidence,
                    )
                    for s in segs
                ],
            )

    async def save_asset(self, relative_path: str, content: bytes) -> str:
        full_path = (self._media_dir / relative_path).resolve()
        root = self._media_dir.resolve()
        if not full_path.is_relative_to(root):
            raise ValueError("Asset path escapes media cache directory.")
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_bytes(content)
        return relative_path

    async def asset_exists(self, relative_path: str) -> bool:
        full_path = (self._media_dir / relative_path).resolve()
        root = self._media_dir.resolve()
        if not full_path.is_relative_to(root):
            return False
        return full_path.exists()

    async def read_asset(self, relative_path: str) -> bytes | None:
        full_path = (self._media_dir / relative_path).resolve()
        root = self._media_dir.resolve()
        if not full_path.is_relative_to(root) or not full_path.is_file():
            return None
        return full_path.read_bytes()


class SQLAlchemyVoiceJobStore:
    """Adapts SQLAlchemy ``voice_jobs`` table (with DB CHECK constraint) to ``JobStatusPort``."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    @staticmethod
    def _to_record(row: VoiceJob) -> VoiceJobRecord:
        return VoiceJobRecord(
            id=row.id,
            video_id=row.video_id,
            transcript_id=row.transcript_id,
            audio_provider=row.audio_provider,
            lipsync_provider=row.lipsync_provider,
            range_start_ms=row.range_start_ms,
            range_end_ms=row.range_end_ms,
            params_json=row.params_json or {},
            status=row.status,  # type: ignore[arg-type]
            preview_start_ms=row.preview_start_ms,
            preview_duration_sec=row.preview_duration_sec,
            preview_asset_path=row.preview_asset_path,
            estimated_cost_micros=row.estimated_cost_micros,
            confirmation_token_hash=row.confirmation_token_hash,
            confirmation_expires_at=row.confirmation_expires_at,
            confirmed_at=row.confirmed_at,
            actual_cost_micros=row.actual_cost_micros,
            output_asset_path=row.output_asset_path,
            error_message=row.error_message,
            created_at=row.created_at,
            completed_at=row.completed_at,
        )

    async def create_voice_job(self, job: VoiceJobRecord) -> VoiceJobRecord:
        async with self._session_factory() as session:
            row = VoiceJob(
                id=job.id,
                video_id=job.video_id,
                transcript_id=job.transcript_id,
                audio_provider=job.audio_provider,
                lipsync_provider=job.lipsync_provider,
                range_start_ms=job.range_start_ms,
                range_end_ms=job.range_end_ms,
                params_json=job.params_json,
                status=job.status,
                preview_start_ms=job.preview_start_ms,
                preview_duration_sec=job.preview_duration_sec,
                preview_asset_path=job.preview_asset_path,
                estimated_cost_micros=job.estimated_cost_micros,
                confirmation_token_hash=job.confirmation_token_hash,
                confirmation_expires_at=job.confirmation_expires_at,
                confirmed_at=job.confirmed_at,
                actual_cost_micros=job.actual_cost_micros,
                output_asset_path=job.output_asset_path,
                error_message=job.error_message,
                created_at=job.created_at,
                completed_at=job.completed_at,
            )
            session.add(row)
            await session.commit()
            await session.refresh(row)
            return self._to_record(row)

    async def get_voice_job(self, job_id: str) -> VoiceJobRecord | None:
        async with self._session_factory() as session:
            row = await session.get(VoiceJob, job_id)
            return self._to_record(row) if row is not None else None

    async def list_voice_jobs(self, video_id: str | None = None) -> list[VoiceJobRecord]:
        async with self._session_factory() as session:
            stmt = select(VoiceJob).order_by(VoiceJob.created_at.desc())
            if video_id is not None:
                stmt = stmt.where(VoiceJob.video_id == video_id)
            rows = list((await session.scalars(stmt)).all())
            return [self._to_record(r) for r in rows]

    async def update_voice_job(self, job: VoiceJobRecord) -> VoiceJobRecord:
        async with self._session_factory() as session:
            row = await session.get(VoiceJob, job.id)
            if row is None:
                raise KeyError(f"VoiceJob '{job.id}' not found.")
            row.status = job.status
            row.preview_asset_path = job.preview_asset_path
            row.confirmation_token_hash = job.confirmation_token_hash
            row.confirmation_expires_at = job.confirmation_expires_at
            row.confirmed_at = job.confirmed_at
            row.actual_cost_micros = job.actual_cost_micros
            row.output_asset_path = job.output_asset_path
            row.error_message = job.error_message
            row.completed_at = job.completed_at
            await session.commit()
            await session.refresh(row)
            return self._to_record(row)

    async def compare_and_swap_voice_job(
        self, expected_status: str, job: VoiceJobRecord
    ) -> bool:
        async with self._session_factory() as session:
            res = await session.execute(
                update(VoiceJob)
                .where(VoiceJob.id == job.id, VoiceJob.status == expected_status)
                .values(
                    status=job.status,
                    params_json=job.params_json,
                    preview_asset_path=job.preview_asset_path,
                    confirmation_token_hash=job.confirmation_token_hash,
                    confirmation_expires_at=job.confirmation_expires_at,
                    confirmed_at=job.confirmed_at,
                    actual_cost_micros=job.actual_cost_micros,
                    output_asset_path=job.output_asset_path,
                    error_message=job.error_message,
                    completed_at=job.completed_at,
                )
                .execution_options(synchronize_session=False)
            )
            if res.rowcount != 1:
                await session.rollback()
                return False
            await session.commit()
            return True


def build_voice_service_deps(
    session_factory: async_sessionmaker[AsyncSession],
    settings: AppSettings,
) -> VoiceServiceDeps:
    """Wire ``kural_voice`` ports to SQLite/SQLAlchemy and local media cache."""
    return VoiceServiceDeps(
        cost_ledger=SQLAlchemyCostLedgerAdapter(session_factory),
        storage=LocalDiskStorageAdapter(session_factory, settings.media_path),
        jobs=SQLAlchemyVoiceJobStore(session_factory),
        secret_key=settings.kural_secret_key,
        provider_keys={
            "elevenlabs": settings.elevenlabs_api_key,
            "sarvam": settings.sarvam_api_key,
            "krisp": settings.krisp_api_key,
            "fish": settings.fish_api_key,
            "modal_token_id": settings.modal_token_id,
            "modal_token_secret": settings.modal_token_secret,
            "heygen": settings.heygen_api_key,
        },
        auto_execute_confirmed=settings.kural_auto_voice_worker,
    )


def session_expiry_utc(days: int = 14) -> datetime:
    return datetime.now(UTC) + timedelta(days=days)
