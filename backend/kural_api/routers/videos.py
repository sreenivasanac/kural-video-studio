"""Videos, ingestion, transcripts, FTS5 search, summaries, Q&A, and exports router."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import tempfile
from pathlib import Path
from typing import Any, Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from ulid import ULID

from kural_api.deps import get_app_settings, get_db_session, require_scope
from kural_api.routers.rss import _resolve_media_path, stream_file_with_range
from kural_api.schemas import (
    ASRRunRequest,
    ASRRunResponse,
    CreateSummaryRequest,
    QARequest,
    QAResponse,
    SearchHitResponse,
    SearchResponse,
    SummaryResponse,
    TranscriptResponse,
    TranscriptTransformRequest,
    VideoDetailResponse,
    VideoIngestRequest,
    VideoIngestResponse,
    VideoOverridesPatchRequest,
    VideoSummaryItem,
)
from kural_core.asr import ASROptions, ASRRouter, transform_chapter_script
from kural_core.asr.language_router import KikiwakeLanguageRouter
from kural_core.budget import BudgetExceededError, BudgetGuard
from kural_core.config import AppSettings
from kural_core.contracts import (
    EffectiveVideoConfig,
    MediaRef,
    TranscriptContract,
    TranscriptSegmentContract,
    WordTiming,
    resolve_effective_config,
)
from kural_core.db import SQLiteFTS5SearchRepo
from kural_core.ingestion import (
    YtDlpWrapper,
    parse_source_url,
    parse_webvtt,
    parse_youtube_json3,
)
from kural_core.llm import (
    LLMRouter,
    ToSViolationError,
    answer_transcript_question,
    assert_tos_safe_provider,
    format_ms_timestamp,
    summarize_transcript,
)
from kural_core.models import (
    ChannelPreset,
    GlobalSettings,
    KeytermPack,
    PromptTemplate,
    Summary,
    Transcript,
    TranscriptSegment,
    User,
    Video,
)
from kural_core.seed import seed_sample_talks


class _BinaryAudioResponse(Response):
    """Binary response class so OpenAPI documents audio/video bytes instead of application/json."""

    media_type = "audio/mp4"


router = APIRouter(prefix="/api", tags=["videos"])
_search_repo = SQLiteFTS5SearchRepo()

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
_UPLOAD_CHUNK_BYTES = 256 * 1024
_AUDIO_EXTS = frozenset({".m4a", ".mp3", ".wav", ".ogg", ".opus", ".aac", ".flac"})
_VIDEO_EXTS = frozenset({".mp4", ".mov", ".mkv", ".webm"})
_ALLOWED_MEDIA_EXTS = _AUDIO_EXTS | _VIDEO_EXTS
_EXT_MIME_TYPES: dict[str, str] = {
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".opus": "audio/opus",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
    ".webm": "video/webm",
}


async def _persist_upload_file(
    upload: UploadFile,
    dest_dir: Path,
    video_id: str,
) -> tuple[Path, int, str, str]:
    """Stream an uploaded media file to disk with size/extension validation and SHA-256."""
    raw_name = Path(upload.filename or "upload.m4a").name
    ext = Path(raw_name).suffix.lower()
    if ext not in _ALLOWED_MEDIA_EXTS:
        allowed_list = ", ".join(sorted(_ALLOWED_MEDIA_EXTS))
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported media format '{ext or '(none)'}'. Allowed: {allowed_list}.",
        )
    dest_dir.mkdir(parents=True, exist_ok=True)
    hasher = hashlib.sha256()
    total_bytes = 0
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=dest_dir, prefix=f".tmp_{video_id}_", suffix=ext, delete=False) as tmp:
            tmp_path = Path(tmp.name)
            while True:
                chunk = await upload.read(_UPLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail=f"Uploaded file exceeds maximum allowed size ({MAX_UPLOAD_BYTES // (1024 * 1024)} MB).",
                    )
                hasher.update(chunk)
                tmp.write(chunk)
        if total_bytes == 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")
        dest_path = (dest_dir / f"{video_id}_{ULID()}{ext}").resolve()
        tmp_path.replace(dest_path)
        tmp_path = None
        return dest_path, total_bytes, hasher.hexdigest(), ext
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        await upload.close()


async def _match_channel_preset(
    session: AsyncSession,
    *,
    channel_id: str | None,
    channel_name: str | None,
    handle: str | None,
    title: str,
) -> ChannelPreset | None:
    presets = list(
        (await session.scalars(select(ChannelPreset).order_by(ChannelPreset.priority.asc()))).all()
    )
    handles = {h.lower() for h in (handle, channel_name) if h}
    for preset in presets:
        rules = preset.match_rules_json or {}
        rule_cids = {str(x) for x in rules.get("channel_ids") or []}
        rule_handles = {str(x).lower() for x in rules.get("channel_handles") or []}
        title_regex = rules.get("title_regex")

        if channel_id and channel_id in rule_cids:
            return preset
        if handles and handles.intersection(rule_handles):
            return preset
        if title_regex:
            try:
                if re.search(str(title_regex), title):
                    return preset
            except re.error:
                continue
    return None


def _preset_to_config_layer(preset: ChannelPreset | None) -> dict[str, Any] | None:
    if preset is None:
        return None
    layer: dict[str, Any] = {
        "channel_preset_id": preset.id,
        "keyterm_pack_id": preset.keyterm_pack_id,
        "asr_provider_chain": list(preset.asr_provider_chain_json or []),
        "pacing": dict(preset.pacing_preset_json or {}),
    }
    if preset.prompt_template_id:
        layer["prompt_template_id"] = preset.prompt_template_id
    if preset.auto_car_export:
        layer["car_export"] = {"enabled": True, "auto_publish_to_rss": True}
    return layer


async def resolve_video_effective_config(
    session: AsyncSession,
    video: Video,
    *,
    quick_preset: dict[str, Any] | None = None,
) -> EffectiveVideoConfig:
    gs = await session.get(GlobalSettings, "default")
    preset = await session.get(ChannelPreset, video.matched_preset_id) if video.matched_preset_id else None
    return resolve_effective_config(
        global_settings=gs.settings_json if gs else None,
        channel_preset=_preset_to_config_layer(preset),
        quick_preset=quick_preset,
        video_overrides=video.overrides_json or None,
    )


def _video_summary_dto(video: Video) -> VideoSummaryItem:
    cache = video.media_cache_json or {}
    local_audio = cache.get("local_path")
    local_video = cache.get("video_local_path")
    has_audio = bool(local_audio and Path(str(local_audio)).is_file())
    has_video = bool(local_video and Path(str(local_video)).is_file())
    return VideoSummaryItem(
        id=video.id,
        source_platform=video.source_platform,
        source_id=video.source_id,
        source_url=video.source_url,
        title=video.title,
        channel_id=video.channel_id,
        channel_name=video.channel_name,
        duration_sec=video.duration_sec,
        thumbnail_url=video.thumbnail_url,
        detected_langs=video.detected_langs_json,
        matched_preset_id=video.matched_preset_id,
        has_cached_audio=has_audio or has_video,
        has_cached_video=has_video,
        status=video.status,
        created_at=video.created_at,
        updated_at=video.updated_at,
    )


async def _load_active_transcript(
    session: AsyncSession, video_id: str, transcript_id: str | None = None
) -> tuple[Transcript, list[TranscriptSegment]]:
    if transcript_id:
        trn = await session.get(Transcript, transcript_id)
        if trn is None or trn.video_id != video_id:
            raise HTTPException(status_code=404, detail="Transcript not found for this video.")
    else:
        trn = await session.scalar(
            select(Transcript)
            .where(Transcript.video_id == video_id, Transcript.is_active.is_(True))
            .order_by(Transcript.created_at.desc())
        )
        if trn is None:
            raise HTTPException(status_code=404, detail="No active transcript available for this video.")
    segs = list(
        (
            await session.scalars(
                select(TranscriptSegment)
                .where(TranscriptSegment.transcript_id == trn.id)
                .order_by(TranscriptSegment.seq.asc())
            )
        ).all()
    )
    return trn, segs


def _segment_to_contract(seg: TranscriptSegment) -> TranscriptSegmentContract:
    return TranscriptSegmentContract(
        id=seg.id,
        seq=seg.seq,
        start_ms=seg.start_ms,
        end_ms=seg.end_ms,
        speaker=seg.speaker,
        text_codemix=seg.text_codemix,
        text_native=seg.text_native,
        text_translit=seg.text_translit,
        text_english=seg.text_english,
        words=[WordTiming.model_validate(w) for w in seg.words_json] if seg.words_json else None,
        avg_confidence=seg.avg_confidence,
    )


@router.post("/videos/ingest", response_model=VideoIngestResponse, status_code=status.HTTP_202_ACCEPTED)
async def ingest_video(
    payload: VideoIngestRequest,
    _user: User = Depends(require_scope("ingest")),
    session: AsyncSession = Depends(get_db_session),
) -> VideoIngestResponse:
    try:
        parsed = parse_source_url(payload.url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    existing = await session.scalar(
        select(Video).where(
            Video.source_platform == parsed.platform,
            Video.source_id == parsed.source_id,
        )
    )
    deduplicated = existing is not None
    if existing is None:
        title = payload.title or f"{parsed.platform.upper()} {parsed.source_id}"
        matched_preset = await _match_channel_preset(
            session,
            channel_id=payload.channel_id,
            channel_name=payload.channel_name,
            handle=parsed.handle,
            title=title,
        )
        video = Video(
            source_platform=parsed.platform,
            source_id=parsed.source_id,
            source_url=parsed.canonical_url,
            title=title,
            channel_id=payload.channel_id,
            channel_name=payload.channel_name or parsed.handle,
            duration_sec=payload.duration_sec,
            thumbnail_url=payload.thumbnail_url,
            matched_preset_id=matched_preset.id if matched_preset else None,
            overrides_json={},
            status="ingesting",
        )
        session.add(video)
        await session.flush()
    else:
        video = existing

    transcript_id: str | None = None
    if payload.captions_raw:
        if payload.captions_format == "json3":
            segs, granularity = parse_youtube_json3(payload.captions_raw)
        else:
            segs, granularity = parse_webvtt(payload.captions_raw)

        # Deactivate prior transcripts when new active captions arrive
        prior = list(
            (await session.scalars(select(Transcript).where(Transcript.video_id == video.id))).all()
        )
        for p in prior:
            p.is_active = False

        trn = Transcript(
            video_id=video.id,
            provider="captions",
            mode="codemix",
            language_code=payload.language_code or "en",
            timestamp_granularity=granularity,
            diarized=False,
            is_active=True,
            cost_usd_micros=0,
            metadata_json={"captions_format": payload.captions_format},
        )
        session.add(trn)
        await session.flush()
        for seg in segs:
            session.add(
                TranscriptSegment(
                    transcript_id=trn.id,
                    seq=seg.seq,
                    start_ms=seg.start_ms,
                    end_ms=seg.end_ms,
                    speaker=seg.speaker,
                    text_codemix=seg.text_codemix,
                    words_json=[w.model_dump() for w in seg.words] if seg.words else None,
                    avg_confidence=seg.avg_confidence,
                )
            )
        if not video.duration_sec and segs:
            video.duration_sec = max(1, segs[-1].end_ms // 1000)
        video.status = "ready"
        transcript_id = trn.id
    elif payload.segments:
        # Validate every pre-parsed segment strictly before modifying DB state
        validated_segments: list[TranscriptSegmentContract] = []
        for idx, raw_seg in enumerate(payload.segments):
            if not isinstance(raw_seg, dict):
                raise HTTPException(status_code=422, detail=f"Segment at index {idx} must be an object.")
            raw_words = raw_seg.get("words")
            if raw_words is None:
                raw_words = raw_seg.get("words_json")
            try:
                if raw_words is not None and not isinstance(raw_words, list):
                    raise ValueError("'words' / 'words_json' must be a list when provided.")
                validated_words = (
                    [WordTiming.model_validate(w) for w in raw_words]
                    if raw_words is not None
                    else None
                )
                seg_contract = TranscriptSegmentContract(
                    seq=int(raw_seg.get("seq", idx)),
                    start_ms=int(raw_seg.get("start_ms", 0)),
                    end_ms=int(raw_seg.get("end_ms", raw_seg.get("start_ms", 0))),
                    speaker=raw_seg.get("speaker"),
                    text_codemix=str(raw_seg.get("text_codemix", "")),
                    text_native=raw_seg.get("text_native"),
                    text_translit=raw_seg.get("text_translit"),
                    text_english=raw_seg.get("text_english"),
                    words=validated_words,
                    avg_confidence=raw_seg.get("avg_confidence"),
                )
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(
                    status_code=422,
                    detail=f"Invalid segment at index {idx}: {exc}",
                ) from exc
            if seg_contract.end_ms < seg_contract.start_ms:
                raise HTTPException(
                    status_code=422,
                    detail=f"Segment at index {idx} has end_ms < start_ms.",
                )
            validated_segments.append(seg_contract)

        # Deactivate prior transcripts only after all segments pass validation
        prior = list(
            (await session.scalars(select(Transcript).where(Transcript.video_id == video.id))).all()
        )
        for p in prior:
            p.is_active = False

        trn = Transcript(
            video_id=video.id,
            provider="captions",
            mode="codemix",
            language_code=payload.language_code or "en",
            timestamp_granularity=payload.timestamp_granularity,
            diarized=False,
            is_active=True,
            cost_usd_micros=0,
            metadata_json={"source": "extension_segments"},
        )
        session.add(trn)
        await session.flush()

        last_end_ms = 0
        for seg_contract in validated_segments:
            last_end_ms = max(last_end_ms, seg_contract.end_ms)
            session.add(
                TranscriptSegment(
                    transcript_id=trn.id,
                    seq=seg_contract.seq,
                    start_ms=seg_contract.start_ms,
                    end_ms=seg_contract.end_ms,
                    speaker=seg_contract.speaker,
                    text_codemix=seg_contract.text_codemix,
                    text_native=seg_contract.text_native,
                    text_translit=seg_contract.text_translit,
                    text_english=seg_contract.text_english,
                    words_json=[w.model_dump() for w in seg_contract.words] if seg_contract.words else None,
                    avg_confidence=seg_contract.avg_confidence,
                )
            )
        if not video.duration_sec and last_end_ms > 0:
            video.duration_sec = max(1, last_end_ms // 1000)
        video.status = "ready"
        transcript_id = trn.id
    elif not deduplicated:
        video.status = "pending"

    await session.commit()
    return VideoIngestResponse(
        video_id=video.id,
        source_platform=video.source_platform,
        source_id=video.source_id,
        canonical_url=video.source_url,
        status=video.status,
        deduplicated=deduplicated,
        matched_preset_id=video.matched_preset_id,
        transcript_id=transcript_id,
    )


@router.post("/videos/upload", response_model=VideoSummaryItem, status_code=status.HTTP_201_CREATED)
async def upload_video_media(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    channel_name: str | None = Form(default=None),
    _user: User = Depends(require_scope("ingest")),
    session: AsyncSession = Depends(get_db_session),
    settings: AppSettings = Depends(get_app_settings),
) -> VideoSummaryItem:
    vid_id = str(ULID())
    safe_filename = Path(file.filename or "upload.m4a").name
    clean_title = (title or "").strip() or Path(safe_filename).stem or f"Uploaded {vid_id[:8]}"
    clean_channel = (channel_name or "").strip() or "Uploaded Media"
    audio_dir = settings.media_path / "audio"
    dest_path, byte_size, sha256, ext = await _persist_upload_file(file, audio_dir, vid_id)
    committed = False
    try:
        duration_sec = await YtDlpWrapper(cookies_file=settings.kural_ytdlp_cookies_file).probe_duration_sec(
            dest_path
        )
        matched_preset = await _match_channel_preset(
            session,
            channel_id=None,
            channel_name=clean_channel,
            handle=None,
            title=clean_title,
        )
        cache_info: dict[str, Any] = {
            "local_path": str(dest_path),
            "byte_size": byte_size,
            "sha256": sha256,
            "cache_host": "server",
        }
        if ext in _VIDEO_EXTS:
            cache_info["video_local_path"] = str(dest_path)
        video = Video(
            id=vid_id,
            source_platform="upload",
            source_id=f"upload_{vid_id}",
            source_url=f"upload://{safe_filename}",
            title=clean_title,
            channel_name=clean_channel,
            duration_sec=duration_sec or None,
            media_cache_json=cache_info,
            matched_preset_id=matched_preset.id if matched_preset else None,
            overrides_json={},
            status="pending",
        )
        session.add(video)
        await session.commit()
        committed = True
        await session.refresh(video)
        return _video_summary_dto(video)
    except Exception:
        if not committed:
            dest_path.unlink(missing_ok=True)
        raise


@router.post("/videos/{video_id}/media", response_model=VideoSummaryItem)
async def attach_video_media(
    video_id: str,
    file: UploadFile = File(...),
    _user: User = Depends(require_scope("ingest")),
    session: AsyncSession = Depends(get_db_session),
    settings: AppSettings = Depends(get_app_settings),
) -> VideoSummaryItem:
    video = await session.get(Video, video_id)
    if video is None:
        await file.close()
        raise HTTPException(status_code=404, detail="Video not found.")
    audio_dir = settings.media_path / "audio"
    dest_path, byte_size, sha256, ext = await _persist_upload_file(file, audio_dir, video.id)
    committed = False
    old_cache = dict(video.media_cache_json or {})
    old_paths = {
        str(old_cache[k])
        for k in ("local_path", "video_local_path")
        if old_cache.get(k)
    }
    try:
        duration_sec = await YtDlpWrapper(cookies_file=settings.kural_ytdlp_cookies_file).probe_duration_sec(
            dest_path
        )
        cache_info = dict(old_cache)
        cache_info.update(
            {
                "local_path": str(dest_path),
                "byte_size": byte_size,
                "sha256": sha256,
                "cache_host": "server",
            }
        )
        if ext in _VIDEO_EXTS:
            cache_info["video_local_path"] = str(dest_path)
        video.media_cache_json = cache_info
        if duration_sec > 0 and not video.duration_sec:
            video.duration_sec = duration_sec
        await session.commit()
        committed = True
    except Exception:
        if not committed:
            dest_path.unlink(missing_ok=True)
        raise
    # Remove superseded files only after commit succeeds and only when no cache slot references them.
    active_paths = {
        str(cache_info[k])
        for k in ("local_path", "video_local_path")
        if cache_info.get(k)
    }
    media_root = settings.media_path.resolve()
    for old_raw in old_paths:
        if old_raw not in active_paths:
            old_path = Path(old_raw).resolve()
            if old_path.is_relative_to(media_root) and old_path.is_file():
                old_path.unlink(missing_ok=True)
    await session.refresh(video)
    return _video_summary_dto(video)


@router.get(
    "/videos/{video_id}/media",
    response_class=_BinaryAudioResponse,
    responses={
        200: {
            "description": "Full source audio or video stream.",
            "content": {"audio/mp4": {"schema": {"type": "string", "format": "binary"}}},
        },
        206: {
            "description": "Partial byte-range media response.",
            "content": {"audio/mp4": {"schema": {"type": "string", "format": "binary"}}},
        },
    },
)
@router.head("/videos/{video_id}/media", include_in_schema=False)
async def stream_video_source_media(
    video_id: str,
    request: Request,
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
    settings: AppSettings = Depends(get_app_settings),
) -> Response:
    video = await session.get(Video, video_id)
    if video is None:
        raise HTTPException(status_code=404, detail="Video not found.")
    cache = video.media_cache_json or {}
    media_root = settings.media_path.resolve()
    media_path: Path | None = None
    for key in ("local_path", "video_local_path"):
        cand = cache.get(key)
        if not cand:
            continue
        p = Path(str(cand))
        resolved = p.resolve() if p.is_file() else (media_root / p).resolve()
        if resolved.is_relative_to(media_root) and resolved.is_file():
            media_path = _resolve_media_path(str(resolved), settings.media_path)
            break
    if media_path is None:
        raise HTTPException(status_code=404, detail="No cached source media for this video.")
    media_type = _EXT_MIME_TYPES.get(media_path.suffix.lower(), "application/octet-stream")
    return stream_file_with_range(
        media_path,
        request,
        media_type=media_type,
        download_filename=media_path.name,
    )


@router.post("/videos/demo-seed", response_model=list[VideoSummaryItem])
async def demo_seed_videos(
    _user: User = Depends(require_scope("ingest")),
    session: AsyncSession = Depends(get_db_session),
) -> list[VideoSummaryItem]:
    videos = await seed_sample_talks(session)
    return [_video_summary_dto(v) for v in videos]


@router.get("/videos", response_model=list[VideoSummaryItem])
async def list_videos(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    status_filter: str | None = Query(None, alias="status"),
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> list[VideoSummaryItem]:
    stmt = select(Video).order_by(Video.created_at.desc()).offset(offset).limit(limit)
    if status_filter:
        stmt = stmt.where(Video.status == status_filter)
    rows = list((await session.scalars(stmt)).all())
    return [_video_summary_dto(r) for r in rows]


@router.get("/videos/{video_id}", response_model=VideoDetailResponse)
async def get_video(
    video_id: str,
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> VideoDetailResponse:
    video = await session.get(Video, video_id)
    if video is None:
        raise HTTPException(status_code=404, detail="Video not found.")
    eff = await resolve_video_effective_config(session, video)
    active_trn = await session.scalar(
        select(Transcript.id)
        .where(Transcript.video_id == video.id, Transcript.is_active.is_(True))
        .order_by(Transcript.created_at.desc())
    )
    summary_count = int(
        await session.scalar(select(func.count(Summary.id)).where(Summary.video_id == video.id)) or 0
    )
    return VideoDetailResponse(
        **_video_summary_dto(video).model_dump(),
        overrides=dict(video.overrides_json or {}),
        effective_config=eff,
        active_transcript_id=active_trn,
        summary_count=summary_count,
    )


@router.delete("/videos/{video_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_video(
    video_id: str,
    _user: User = Depends(require_scope("ingest")),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    video = await session.get(Video, video_id)
    if video is None:
        raise HTTPException(status_code=404, detail="Video not found.")
    await session.delete(video)
    await session.commit()


@router.patch("/videos/{video_id}/overrides", response_model=VideoDetailResponse)
async def patch_video_overrides(
    video_id: str,
    payload: VideoOverridesPatchRequest,
    _user: User = Depends(require_scope("ingest")),
    session: AsyncSession = Depends(get_db_session),
) -> VideoDetailResponse:
    video = await session.get(Video, video_id)
    if video is None:
        raise HTTPException(status_code=404, detail="Video not found.")
    merged_overrides = dict(video.overrides_json or {})
    merged_overrides.update(payload.overrides)
    video.overrides_json = merged_overrides
    # Validate resolved effective config before persisting
    eff = await resolve_video_effective_config(session, video, quick_preset=payload.quick_preset)
    await session.commit()
    await session.refresh(video)
    active_trn = await session.scalar(
        select(Transcript.id)
        .where(Transcript.video_id == video.id, Transcript.is_active.is_(True))
        .order_by(Transcript.created_at.desc())
    )
    summary_count = int(
        await session.scalar(select(func.count(Summary.id)).where(Summary.video_id == video.id)) or 0
    )
    return VideoDetailResponse(
        **_video_summary_dto(video).model_dump(),
        overrides=dict(video.overrides_json or {}),
        effective_config=eff,
        active_transcript_id=active_trn,
        summary_count=summary_count,
    )


@router.get("/videos/{video_id}/transcript", response_model=TranscriptResponse)
async def get_video_transcript(
    video_id: str,
    transcript_id: str | None = Query(default=None),
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> TranscriptResponse:
    trn, segs = await _load_active_transcript(session, video_id, transcript_id)
    return TranscriptResponse(
        id=trn.id,
        video_id=trn.video_id,
        provider=trn.provider,
        mode=trn.mode,
        language_code=trn.language_code,
        keyterm_pack_id=trn.keyterm_pack_id,
        timestamp_granularity=trn.timestamp_granularity,  # type: ignore[arg-type]
        diarized=trn.diarized,
        is_active=trn.is_active,
        cost_usd_micros=trn.cost_usd_micros,
        segments=[_segment_to_contract(s) for s in segs],
        created_at=trn.created_at,
    )


@router.post("/videos/{video_id}/asr", response_model=ASRRunResponse)
async def run_video_asr(
    video_id: str,
    payload: ASRRunRequest,
    request: Request,
    _user: User = Depends(require_scope("ingest")),
    session: AsyncSession = Depends(get_db_session),
    settings: AppSettings = Depends(get_app_settings),
) -> ASRRunResponse:
    video = await session.get(Video, video_id)
    if video is None:
        raise HTTPException(status_code=404, detail="Video not found.")
    eff = await resolve_video_effective_config(session, video)
    asr_router: ASRRouter = request.app.state.asr_router
    provider_chain = payload.provider_chain or list(eff.asr_provider_chain)
    if not provider_chain:
        provider_chain = ["sarvam:saaras:v4", "captions"]

    pack_id = payload.keyterm_pack_id or eff.keyterm_pack_id
    keyterms: list[str] = list(eff.extra_keyterms) + list(payload.extra_keyterms)
    if pack_id:
        pack = await session.get(KeytermPack, pack_id)
        if pack:
            keyterms.extend(str(t.get("term", "")) for t in (pack.terms_json or []) if t.get("term"))

    cache = dict(video.media_cache_json or {})
    local_audio_path = cache.get("local_path")
    audio_ref = MediaRef(
        video_id=video.id,
        local_path=local_audio_path,
        remote_url=video.source_url,
        duration_sec=video.duration_sec or 0,
        byte_size=cache.get("byte_size"),
        sha256=cache.get("sha256"),
        cache_host=cache.get("cache_host", "server"),
    )

    if local_audio_path and Path(local_audio_path).exists() and audio_ref.duration_sec == 0:
        probed = await YtDlpWrapper(cookies_file=settings.kural_ytdlp_cookies_file).probe_duration_sec(
            Path(local_audio_path)
        )
        if probed > 0:
            audio_ref = audio_ref.model_copy(update={"duration_sec": probed})
            video.duration_sec = probed
            await session.flush()

    opts = ASROptions(
        mode=payload.mode,
        language_code=payload.language_code,
        keyterms=keyterms,
        diarize=payload.diarize,
    )

    kikiwake_lang: str | None = None
    kikiwake_router = KikiwakeLanguageRouter()
    if (
        eff.enable_kikiwake_router
        and opts.language_code == "unknown"
        and local_audio_path
        and Path(local_audio_path).exists()
    ):
        det = await asyncio.to_thread(kikiwake_router.detect, local_audio_path)
        if det.available and det.language_code != "unknown" and det.confidence >= 0.5:
            opts.language_code = det.language_code
            kikiwake_lang = det.language_code

    # Per-provider fallback loop: fetch subtitles for free captions first, download audio only
    # when needed for a paid/local ASR provider, and enforce BudgetGuard per paid attempt.
    guard = BudgetGuard()
    ytdlp = YtDlpWrapper(cookies_file=settings.kural_ytdlp_cookies_file)
    draft = None
    reservation = None
    errors: list[str] = []
    audio_ready = bool(local_audio_path and Path(local_audio_path).exists())

    for pid in provider_chain:
        adapter = asr_router.get(pid)
        if adapter is None:
            errors.append(f"{pid}: not registered")
            continue
        if not adapter.is_available():
            errors.append(f"{pid}: unavailable")
            continue

        if pid == "captions":
            if not opts.raw_captions and ytdlp.is_available():
                try:
                    sub_res = await ytdlp.fetch_subtitles(
                        video.source_url, video.id, settings.media_path / "subs"
                    )
                    if sub_res is not None:
                        sub_fmt, sub_text = sub_res
                        opts.captions_format = "json3" if sub_fmt == "json3" else "vtt"
                        opts.raw_captions = sub_text
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"captions: subtitle fetch failed ({exc})")
            if not opts.raw_captions:
                errors.append("captions: unavailable for this video")
                continue
        elif not audio_ready and ytdlp.is_available():
            out_dir = settings.media_path / "audio"
            try:
                audio_ref = await ytdlp.download_audio(video.source_url, video.id, out_dir)
                cache.update(
                    {
                        "local_path": audio_ref.local_path,
                        "byte_size": audio_ref.byte_size,
                        "sha256": audio_ref.sha256,
                        "cache_host": "daemon" if settings.kural_dev_mode else "server",
                    }
                )
                video.media_cache_json = cache
                if audio_ref.duration_sec and not video.duration_sec:
                    video.duration_sec = audio_ref.duration_sec
                await session.commit()
                audio_ready = True
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{pid}: audio download failed ({exc})")
                continue

            if eff.enable_kikiwake_router and opts.language_code == "unknown" and audio_ref.local_path:
                det = await asyncio.to_thread(kikiwake_router.detect, audio_ref.local_path)
                if det.available and det.language_code != "unknown" and det.confidence >= 0.5:
                    opts.language_code = det.language_code
                    kikiwake_lang = det.language_code

        attempt_res = None
        est_micros = adapter.estimate_cost_micros(audio_ref.duration_sec or 60, opts)
        if est_micros > 0:
            try:
                attempt_res = await guard.check_and_reserve(
                    session,
                    category="asr",
                    provider=pid,
                    units_estimated=float(audio_ref.duration_sec or 0),
                    unit_type="audio_sec",
                    estimated_cost_micros=est_micros,
                    budget_config=eff.compute_budget,
                    video_id=video.id,
                )
                await session.commit()
            except BudgetExceededError as exc:
                raise HTTPException(status_code=402, detail=str(exc)) from exc

        try:
            draft = await adapter.transcribe(audio_ref, opts)
            reservation = attempt_res
            break
        except Exception as exc:  # noqa: BLE001
            if attempt_res is not None:
                await guard.release_reservation(session, attempt_res.ledger_id)
                await session.commit()
            errors.append(f"{pid}: {exc}")
            continue

    if draft is None:
        raise HTTPException(
            status_code=502,
            detail="All ASR providers in chain failed: " + "; ".join(errors),
        )

    if reservation is not None:
        await guard.reconcile_actual(
            session,
            reservation.ledger_id,
            actual_cost_micros=draft.cost_usd_micros,
            units_consumed=float(audio_ref.duration_sec or 0),
        )
        # Commit before waiting on video_lock so SQLite releases its write lock immediately.
        await session.commit()

    # Serialize final deactivate-and-insert per video (provider I/O stays outside the lock)
    locks: dict[str, asyncio.Lock] = getattr(request.app.state, "transcript_locks", {})
    video_lock = locks.setdefault(video.id, asyncio.Lock())
    request.app.state.transcript_locks = locks

    async with video_lock:
        await session.execute(
            update(Transcript)
            .where(Transcript.video_id == video.id, Transcript.is_active.is_(True))
            .values(is_active=False)
        )

        trn = Transcript(
            video_id=video.id,
            provider=draft.provider,
            mode=draft.mode,
            language_code=draft.language_code,
            keyterm_pack_id=pack_id,
            timestamp_granularity=draft.timestamp_granularity,
            diarized=draft.diarized,
            is_active=True,
            cost_usd_micros=draft.cost_usd_micros,
            metadata_json=draft.metadata,
        )
        session.add(trn)
        await session.flush()

        created_segs: list[TranscriptSegment] = []
        for seg in draft.segments:
            row = TranscriptSegment(
                transcript_id=trn.id,
                seq=seg.seq,
                start_ms=seg.start_ms,
                end_ms=seg.end_ms,
                speaker=seg.speaker,
                text_codemix=seg.text_codemix,
                text_native=seg.text_native,
                text_translit=seg.text_translit,
                text_english=seg.text_english,
                words_json=[w.model_dump() for w in seg.words] if seg.words else None,
                avg_confidence=seg.avg_confidence,
            )
            session.add(row)
            created_segs.append(row)

        if not video.duration_sec and draft.segments:
            video.duration_sec = max(1, draft.segments[-1].end_ms // 1000)
        video.status = "ready"
        await session.commit()
        await session.refresh(trn)

    metadata_out = dict(draft.metadata)
    if kikiwake_lang is not None:
        metadata_out["kikiwake_language_code"] = kikiwake_lang

    return ASRRunResponse(
        video_id=video.id,
        transcript=TranscriptResponse(
            id=trn.id,
            video_id=trn.video_id,
            provider=trn.provider,
            mode=trn.mode,
            language_code=trn.language_code,
            keyterm_pack_id=trn.keyterm_pack_id,
            timestamp_granularity=trn.timestamp_granularity,  # type: ignore[arg-type]
            diarized=trn.diarized,
            is_active=trn.is_active,
            cost_usd_micros=trn.cost_usd_micros,
            segments=[_segment_to_contract(s) for s in created_segs],
            created_at=trn.created_at,
        ),
        cost_ledger_id=reservation.ledger_id if reservation else None,
        metadata=metadata_out,
    )


@router.post("/videos/{video_id}/transcript/transform", response_model=TranscriptResponse)
async def transform_video_transcript(
    video_id: str,
    payload: TranscriptTransformRequest,
    _user: User = Depends(require_scope("ingest")),
    session: AsyncSession = Depends(get_db_session),
) -> TranscriptResponse:
    trn, _segs = await _load_active_transcript(session, video_id)
    keyterms: list[str] = []
    if trn.keyterm_pack_id:
        pack = await session.get(KeytermPack, trn.keyterm_pack_id)
        if pack:
            keyterms = [str(t.get("term", "")) for t in (pack.terms_json or []) if t.get("term")]

    await transform_chapter_script(
        session,
        transcript_id=trn.id,
        target_script=payload.target_script,
        start_ms=payload.start_ms,
        end_ms=payload.end_ms,
        keyterms=keyterms,
    )
    await session.commit()
    trn, updated_segs = await _load_active_transcript(session, video_id, trn.id)
    return TranscriptResponse(
        id=trn.id,
        video_id=trn.video_id,
        provider=trn.provider,
        mode=trn.mode,
        language_code=trn.language_code,
        keyterm_pack_id=trn.keyterm_pack_id,
        timestamp_granularity=trn.timestamp_granularity,  # type: ignore[arg-type]
        diarized=trn.diarized,
        is_active=trn.is_active,
        cost_usd_micros=trn.cost_usd_micros,
        segments=[_segment_to_contract(s) for s in updated_segs],
        created_at=trn.created_at,
    )


@router.get("/search", response_model=SearchResponse)
async def search_transcripts(
    q: str = Query(..., min_length=1, max_length=200),
    video_id: str | None = Query(default=None),
    limit: int = Query(25, ge=1, le=100),
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> SearchResponse:
    hits = await _search_repo.search(session, q, video_id=video_id, limit=limit)
    return SearchResponse(
        query=q,
        hits=[
            SearchHitResponse(
                segment_id=h.segment_id,
                transcript_id=h.transcript_id,
                video_id=h.video_id,
                video_title=h.video_title,
                seq=h.seq,
                start_ms=h.start_ms,
                end_ms=h.end_ms,
                speaker=h.speaker,
                text_codemix=h.text_codemix,
                text_native=h.text_native,
                text_translit=h.text_translit,
                text_english=h.text_english,
                rank=h.rank,
            )
            for h in hits
        ],
    )


def _extractive_fallback_summary(
    title: str, segments: list[TranscriptSegmentContract], template_name: str
) -> tuple[str, dict[str, Any]]:
    chapters = [
        {
            "title": seg.text_codemix[:64],
            "start_ms": seg.start_ms,
            "end_ms": seg.end_ms,
            "timestamp": format_ms_timestamp(seg.start_ms),
        }
        for seg in segments[:8]
    ]
    bullet_lines = [f"- **[{c['timestamp']}]** {c['title']}" for c in chapters]
    md = (
        f"# {title}\n\n"
        f"_Generated via offline extractive fallback ({template_name}) — configure a ToS-safe LLM key "
        f"or local Ollama/LM Studio for generative notes._\n\n"
        f"## Timestamped Highlights\n" + "\n".join(bullet_lines)
    )
    return md, {"chapters": chapters, "fallback": True}


@router.post("/videos/{video_id}/summaries", response_model=SummaryResponse, status_code=201)
async def create_summary(
    video_id: str,
    payload: CreateSummaryRequest,
    request: Request,
    _user: User = Depends(require_scope("ingest")),
    session: AsyncSession = Depends(get_db_session),
) -> SummaryResponse:
    video = await session.get(Video, video_id)
    if video is None:
        raise HTTPException(status_code=404, detail="Video not found.")
    trn, segs = await _load_active_transcript(session, video_id, payload.transcript_id)
    eff = await resolve_video_effective_config(session, video)

    tpl_id = payload.prompt_template_id or eff.prompt_template_id
    tpl = await session.get(PromptTemplate, tpl_id) if tpl_id else None
    if tpl is None:
        tpl = await session.scalar(
            select(PromptTemplate).where(PromptTemplate.kind == "summary", PromptTemplate.is_default.is_(True))
        )

    provider_chain = [payload.llm_provider] if payload.llm_provider else list(eff.llm_provider_chain)
    try:
        provider_chain = [assert_tos_safe_provider(p) for p in provider_chain]
    except ToSViolationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    keyterms: list[str] = list(eff.extra_keyterms)
    pack_id = trn.keyterm_pack_id or eff.keyterm_pack_id
    if pack_id:
        pack = await session.get(KeytermPack, pack_id)
        if pack:
            keyterms.extend(str(t.get("term", "")) for t in (pack.terms_json or []) if t.get("term"))

    contract_segs = [_segment_to_contract(s) for s in segs]
    transcript_contract = TranscriptContract(
        id=trn.id,
        video_id=video.id,
        provider=trn.provider,
        mode=trn.mode,  # type: ignore[arg-type]
        language_code=trn.language_code,
        timestamp_granularity=trn.timestamp_granularity,  # type: ignore[arg-type]
        diarized=trn.diarized,
        segments=contract_segs,
    )

    llm_router: LLMRouter = request.app.state.llm_router
    try:
        resp = await summarize_transcript(
            llm_router,
            title=video.title,
            duration_sec=video.duration_sec or 0,
            transcript=transcript_contract,
            system_prompt=tpl.system_prompt if tpl else "Summarize this transcript accurately.",
            user_prompt_template=tpl.user_prompt_template if tpl else "{{transcript}}",
            keyterms=keyterms,
            provider_chain=provider_chain,
        )
        content_md = resp.content
        structured = resp.metadata
        llm_provider = resp.provider
        llm_model = resp.model
        in_tok, out_tok = resp.input_tokens, resp.output_tokens
        cost_micros, latency_ms = resp.cost_usd_micros, resp.latency_ms
    except Exception:  # noqa: BLE001
        content_md, structured = _extractive_fallback_summary(
            video.title, contract_segs, tpl.name if tpl else "default"
        )
        llm_provider = provider_chain[0] if provider_chain else "unknown"
        llm_model = payload.llm_model or "local-extractive-fallback"
        in_tok, out_tok, cost_micros, latency_ms = 0, 0, 0, 5

    row = Summary(
        video_id=video.id,
        transcript_id=trn.id,
        prompt_template_id=tpl.id if tpl else None,
        llm_provider=llm_provider,
        llm_model=llm_model,
        content_md=content_md,
        structured_json=structured,
        input_tokens=in_tok,
        output_tokens=out_tok,
        cost_usd_micros=cost_micros,
        latency_ms=latency_ms,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)

    return SummaryResponse(
        id=row.id,
        video_id=row.video_id,
        transcript_id=row.transcript_id,
        prompt_template_id=row.prompt_template_id,
        llm_provider=row.llm_provider,
        llm_model=row.llm_model,
        content_md=row.content_md,
        structured_json=row.structured_json,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        cost_usd_micros=row.cost_usd_micros,
        latency_ms=row.latency_ms,
        created_at=row.created_at,
    )


@router.get("/videos/{video_id}/summaries", response_model=list[SummaryResponse])
async def list_summaries(
    video_id: str,
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> list[SummaryResponse]:
    rows = list(
        (
            await session.scalars(
                select(Summary)
                .where(Summary.video_id == video_id)
                .order_by(Summary.created_at.desc())
            )
        ).all()
    )
    return [
        SummaryResponse(
            id=r.id,
            video_id=r.video_id,
            transcript_id=r.transcript_id,
            prompt_template_id=r.prompt_template_id,
            llm_provider=r.llm_provider,
            llm_model=r.llm_model,
            content_md=r.content_md,
            structured_json=r.structured_json,
            input_tokens=r.input_tokens,
            output_tokens=r.output_tokens,
            cost_usd_micros=r.cost_usd_micros,
            latency_ms=r.latency_ms,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post("/videos/{video_id}/qa", response_model=QAResponse)
async def qa_video(
    video_id: str,
    payload: QARequest,
    request: Request,
    _user: User = Depends(require_scope("ingest")),
    session: AsyncSession = Depends(get_db_session),
) -> QAResponse:
    video = await session.get(Video, video_id)
    if video is None:
        raise HTTPException(status_code=404, detail="Video not found.")
    trn, segs = await _load_active_transcript(session, video_id, payload.transcript_id)
    eff = await resolve_video_effective_config(session, video)

    provider_chain = [payload.llm_provider] if payload.llm_provider else list(eff.llm_provider_chain)
    try:
        provider_chain = [assert_tos_safe_provider(p) for p in provider_chain]
    except ToSViolationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    contract_segs = [_segment_to_contract(s) for s in segs]
    transcript_contract = TranscriptContract(
        id=trn.id,
        video_id=video.id,
        provider=trn.provider,
        mode=trn.mode,  # type: ignore[arg-type]
        language_code=trn.language_code,
        timestamp_granularity=trn.timestamp_granularity,  # type: ignore[arg-type]
        diarized=trn.diarized,
        segments=contract_segs,
    )

    # Keyword-based citations from transcript segments
    q_terms = {w.lower() for w in re.findall(r"[\w\u0900-\u097F\u0B80-\u0BFF]{3,}", payload.question)}
    matched_segs = [
        s for s in contract_segs if any(t in s.text_codemix.lower() for t in q_terms)
    ][:5] or contract_segs[:2]
    citations = [
        {"start_ms": s.start_ms, "timestamp": format_ms_timestamp(s.start_ms), "excerpt": s.text_codemix}
        for s in matched_segs
    ]

    llm_router: LLMRouter = request.app.state.llm_router
    try:
        resp = await answer_transcript_question(
            llm_router,
            title=video.title,
            transcript=transcript_contract,
            question=payload.question,
            keyterms=eff.extra_keyterms,
            provider_chain=provider_chain,
        )
        return QAResponse(
            video_id=video.id,
            transcript_id=trn.id,
            question=payload.question,
            answer_md=resp.content,
            llm_provider=resp.provider,
            llm_model=resp.model,
            citations=citations,
            cost_usd_micros=resp.cost_usd_micros,
        )
    except Exception:  # noqa: BLE001
        excerpts = "\n".join(f"- **[{c['timestamp']}]** {c['excerpt']}" for c in citations)
        return QAResponse(
            video_id=video.id,
            transcript_id=trn.id,
            question=payload.question,
            answer_md=f"Relevant transcript excerpts for your question:\n\n{excerpts}",
            llm_provider=provider_chain[0] if provider_chain else "unknown",
            llm_model="local-extractive-fallback",
            citations=citations,
            cost_usd_micros=0,
        )


def _ms_to_srt(ms: int) -> str:
    h, rem = divmod(max(0, ms), 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, millis = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{millis:03d}"


def _ms_to_vtt(ms: int) -> str:
    return _ms_to_srt(ms).replace(",", ".")


@router.get("/videos/{video_id}/export")
async def export_video(
    video_id: str,
    export_format: Literal["md", "srt", "vtt", "json"] = Query("md", alias="format"),
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    video = await session.get(Video, video_id)
    if video is None:
        raise HTTPException(status_code=404, detail="Video not found.")
    trn, segs = await _load_active_transcript(session, video_id)

    if export_format == "srt":
        blocks = [
            f"{idx}\n{_ms_to_srt(s.start_ms)} --> {_ms_to_srt(s.end_ms)}\n{s.text_codemix}\n"
            for idx, s in enumerate(segs, start=1)
        ]
        return Response(content="\n".join(blocks), media_type="application/x-subrip")

    if export_format == "vtt":
        blocks = ["WEBVTT\n"]
        for s in segs:
            blocks.append(f"{_ms_to_vtt(s.start_ms)} --> {_ms_to_vtt(s.end_ms)}\n{s.text_codemix}\n")
        return Response(content="\n".join(blocks), media_type="text/vtt")

    if export_format == "json":
        payload = {
            "video": _video_summary_dto(video).model_dump(mode="json"),
            "transcript": {
                "id": trn.id,
                "provider": trn.provider,
                "mode": trn.mode,
                "timestamp_granularity": trn.timestamp_granularity,
                "segments": [_segment_to_contract(s).model_dump(mode="json") for s in segs],
            },
        }
        return Response(content=json.dumps(payload, indent=2, ensure_ascii=False), media_type="application/json")

    # Markdown export
    lines = [
        f"# {video.title}",
        "",
        f"- Source: {video.source_url}",
        f"- Transcript Provider: `{trn.provider}` (`{trn.mode}`, granularity: `{trn.timestamp_granularity}`)",
        "",
        "## Transcript",
        "",
    ]
    for s in segs:
        ts = format_ms_timestamp(s.start_ms)
        speaker = f"**{s.speaker}:** " if s.speaker else ""
        lines.append(f"- `[{ts}]` {speaker}{s.text_codemix}")
    return Response(content="\n".join(lines) + "\n", media_type="text/markdown; charset=utf-8")
