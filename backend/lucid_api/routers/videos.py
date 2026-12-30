"""Adding videos, reading them, and the paid text features."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from lucid_api.schemas import (
    Artifact,
    Comments,
    Engine,
    Insights,
    JobOut,
    Lang,
    Overrides,
    Rendered,
    Script,
    SilenceMap,
    Style,
    Summary,
    TranscriptOut,
    VideoCard,
    VideoOut,
    Waveform,
)
from lucid_api.security import CurrentUser
from lucid_core import (
    analysis,
    budget,
    jobs,
    media,
    pipeline,
    renders,
    settings_resolver,
    youtube,
)
from lucid_core.config import get_settings
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError, not_found
from lucid_core.keys import find_key
from lucid_core.llm import Model, estimate, find_model
from lucid_core.models import (
    ChannelPreset,
    Job,
    MediaArtifact,
    Transcript,
    UserSettings,
    Video,
    now,
)
from lucid_core.urls import SourceRef, parse_source_url
from lucid_core.youtube import VideoInfo

router = APIRouter(prefix="/api/videos", tags=["videos"])

ConfirmedMax = Annotated[
    int | None, Field(ge=0, description="The most the person agreed to spend, in micro-USD")
]


class EstimateIn(BaseModel):
    url: str = Field(max_length=2000)
    engine: Engine = "auto"
    model_id: str | None = None


class IngestIn(EstimateIn):
    confirmed_max_micro_usd: ConfirmedMax = None
    force: bool = Field(False, description="Read the video again even if it is already saved")


class EstimateOut(BaseModel):
    title: str
    duration_sec: int
    micro_usd: int
    requires_confirmation: bool
    remaining_micro_usd: int
    existing_video_id: str | None


class IngestOut(BaseModel):
    video_id: str
    job_id: str | None
    duplicate: bool


class TranscribeIn(BaseModel):
    engine: Engine = "auto"
    model_id: str | None = None
    confirmed_max_micro_usd: ConfirmedMax = None


class PatchIn(BaseModel):
    native_lang: Lang | None = Field(description="Script switcher language, or null to hide it")
    keyterms: list[Annotated[str, Field(max_length=64)]] | None = Field(None, max_length=50)


class AnalyzeIn(BaseModel):
    kind: Literal["insights", "summary", "comments"] = "insights"
    style: Style = "insightful"
    focus: str = Field("", max_length=300)
    model_id: str | None = None
    regenerate: bool = False
    confirmed_max_micro_usd: ConfirmedMax = None


class AnalyzeOut(BaseModel):
    kind: str
    model_id: str
    insights: Insights | None = None
    summary: Summary | None = None
    comments: Comments | None = None


class ScriptIn(BaseModel):
    script: Script
    model_id: str | None = None
    confirmed_max_micro_usd: ConfirmedMax = None


class ScriptOut(BaseModel):
    script: Script
    lines: list[str]


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    model_id: str | None = None
    confirmed_max_micro_usd: ConfirmedMax = None


class Citation(BaseModel):
    sec: int
    label: str
    snippet: str


class AskOut(BaseModel):
    answer: str
    citations: list[Citation]


# Helpers ----------------------------------------------------------------------------------------


def own_video(session: Session, video_id: str, user_id: str) -> Video:
    video = session.get(Video, video_id)
    if video is None or video.user_id != user_id:
        raise not_found("Video")
    return video


def load_video(video_id: str, user_id: str) -> Video:
    with read_session() as session:
        return own_video(session, video_id, user_id)


def pick_model(user_id: str, model_id: str | None) -> Model:
    if not model_id:
        with read_session() as session:
            row = session.get(UserSettings, user_id)
        model_id = (row.default_model if row else None) or get_settings().default_model
    return find_model(model_id)


def pick_engine(asked: Engine, choices: settings_resolver.Choices) -> str:
    """What was asked for, or what the channel's preset says."""
    return choices.engine or asked if asked == "auto" else asked


def _find_existing(user_id: str, ref: SourceRef) -> Video | None:
    with read_session() as session:
        return session.scalar(
            select(Video).where(
                Video.user_id == user_id,
                Video.platform == ref.platform,
                Video.source_id == ref.source_id,
            )
        )


def _check_length(info: VideoInfo) -> None:
    limit = get_settings().upload_max_hours
    if info.duration_sec > limit * 3600:
        raise LucidError(422, "too_long", f"Lucid reads videos up to {limit:g} hours long.")


# Adding -----------------------------------------------------------------------------------------


@router.post("/estimate")
def estimate_video(body: EstimateIn, user: CurrentUser) -> EstimateOut:
    ref = parse_source_url(body.url)
    existing = _find_existing(user.id, ref)
    info = pipeline.describe(ref, user.id)
    _check_length(info)
    choices = settings_resolver.for_channel(user.id, info.channel, info.handle)
    model = pick_model(user.id, body.model_id or choices.model_id)
    engine = pick_engine(body.engine, choices)
    indic = pipeline.guess_language(user.id, info.title, info.channel, info.handle) is not None
    _, cost = pipeline.plan_job(
        user.id, engine, ref.platform, info.duration_sec, indic, model, False, choices
    )
    with read_session() as session:
        spent, allowed = budget.month_spend(session, user.id), budget.limits(session, user.id)
    return EstimateOut(
        title=info.title,
        duration_sec=info.duration_sec,
        micro_usd=cost,
        requires_confirmation=cost > allowed.confirm_micro_usd,
        remaining_micro_usd=max(0, allowed.monthly_micro_usd - spent),
        existing_video_id=existing.id if existing else None,
    )


@router.post("/ingest", status_code=202)
def ingest(body: IngestIn, user: CurrentUser) -> IngestOut:
    ref = parse_source_url(body.url)
    existing = _find_existing(user.id, ref)
    if existing and not body.force and existing.status != "failed":
        return IngestOut(video_id=existing.id, job_id=None, duplicate=True)

    try:
        info = pipeline.describe(ref, user.id)
    except LucidError as error:
        if ref.platform != "x":
            raise
        # The page can still show the post itself, with an upload as the way forward.
        return _save_unreadable_post(user.id, ref, error)
    _check_length(info)
    choices = settings_resolver.for_channel(user.id, info.channel, info.handle)
    model = pick_model(user.id, body.model_id or choices.model_id)
    engine = pick_engine(body.engine, choices)
    language = pipeline.guess_language(user.id, info.title, info.channel, info.handle)
    params, cost = pipeline.plan_job(
        user.id,
        engine,
        ref.platform,
        info.duration_sec,
        language is not None,
        model,
        False,
        choices,
    )
    with write_session() as session:
        video = _upsert_video(session, user.id, ref, info)
        if not video.indic_override:
            video.native_lang, video.indic_mode = language, language is not None
        job = jobs.enqueue(
            session,
            video,
            "ingest",
            params,
            params["engines"][0],
            cost,
            body.confirmed_max_micro_usd,
        )
    return IngestOut(video_id=video.id, job_id=job.id, duplicate=False)


def _upsert_video(session: Session, user_id: str, ref: SourceRef, info: VideoInfo) -> Video:
    video = session.scalar(
        select(Video).where(
            Video.user_id == user_id,
            Video.platform == ref.platform,
            Video.source_id == ref.source_id,
        )
    )
    if video is None:
        video = Video(user_id=user_id, platform=ref.platform, source_id=ref.source_id)
        session.add(video)
    video.source_url = ref.url
    video.title, video.channel, video.description = info.title, info.channel, info.description
    video.channel_handle = info.handle or video.channel_handle
    video.duration_sec, video.embeddable = info.duration_sec, info.embeddable
    video.metadata_expires_at = now() + youtube.ttl() if info.from_api else None
    session.flush()
    return video


def _save_unreadable_post(user_id: str, ref: SourceRef, error: LucidError) -> IngestOut:
    with write_session() as session:
        video = _upsert_video(session, user_id, ref, VideoInfo(title="Post on X"))
        video.status, video.error_code, video.error_message = "failed", error.code, error.message
    return IngestOut(video_id=video.id, job_id=None, duplicate=False)


def refresh_source(video: Video) -> Video:
    """Look a saved YouTube link up again before it is read again: it may not be public any more,
    and its length may have been dropped by the 30-day rule. Raises when there is no answer."""
    ref = parse_source_url(video.source_url or "")
    info = pipeline.describe(ref, video.user_id)
    _check_length(info)
    with write_session() as session:
        return _upsert_video(session, video.user_id, ref, info)


# Reading ----------------------------------------------------------------------------------------


@router.get("")
def list_videos(
    user: CurrentUser, q: Annotated[str, Query(max_length=100)] = ""
) -> list[VideoCard]:
    """Newest first. `q` searches titles, channels and everything said in the transcripts."""
    query = select(Video).where(Video.user_id == user.id).order_by(Video.created_at.desc())
    words = q.strip()
    with read_session() as session:
        rows = session.scalars(query).all()
        matches = _search_transcripts(session, user.id, words) if words else {}
    if words:
        needle = words.casefold()
        rows = [
            r
            for r in rows
            if r.id in matches or needle in r.title.casefold() or needle in r.channel.casefold()
        ]
    cards = []
    for row in rows:
        card = VideoCard.model_validate(row, from_attributes=True)
        card.match, card.match_script = matches.get(row.id, (None, None))
        cards.append(card)
    return cards


def _search_transcripts(
    session: Session, user_id: str, words: str
) -> dict[str, tuple[str, Script]]:
    """First matching line per video and its script, as spoken if possible. The trigram index needs
    3 characters, so shorter searches scan. The other scripts only show on talks with a language."""
    if len(words) >= 3:
        where, value = "transcript_fts MATCH ?", '"' + words.replace('"', '""') + '"'
    else:
        escaped = words.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where, value = "text LIKE ? ESCAPE '\\'", f"%{escaped}%"
    rows = session.connection().exec_driver_sql(
        f"SELECT f.video_id, f.text, f.script FROM transcript_fts f "
        f"JOIN videos v ON v.id = f.video_id WHERE v.user_id = ? AND {where} "
        f"AND (f.script = 'codemix' OR v.native_lang IS NOT NULL) "
        f"ORDER BY f.script = 'codemix', f.seq DESC",
        (user_id, value),
    )
    return {video_id: (text, script) for video_id, text, script in rows}


@router.get("/{video_id}")
def get_video(video_id: str, user: CurrentUser) -> VideoOut:
    with read_session() as session:
        video = own_video(session, video_id, user.id)
        transcript = session.get(Transcript, video_id)
        artifact = media.source_artifact(session, video_id)
        paced_mp4 = media.rendered_artifact(session, video_id, "paced_mp4")
        car_m4a = media.rendered_artifact(session, video_id, "car_m4a")
        job = _newest_job(session, video_id, jobs.READING)
        render_jobs = [_newest_job(session, video_id, (kind,)) for kind in jobs.MEDIA]
        choices = settings_resolver.for_video(session, video)
        silence_map = renders.silence_map(session, video)
    summary = analysis.latest(video_id, "summary", "")
    insights = analysis.latest(video_id, "insights", "insightful")
    card = VideoCard.model_validate(video, from_attributes=True)
    # Early versions also saved bars guessed from the text. Only measured sound is shown.
    measured = video.waveform and video.waveform["source"] == "audio"
    return VideoOut(
        **card.model_dump(),
        embeddable=video.embeddable,
        indic_mode=video.indic_mode,
        native_lang=video.native_lang,
        indic_override=video.indic_override,
        error_code=video.error_code,
        error_message=video.error_message,
        waveform=Waveform.model_validate(video.waveform) if measured else None,
        transcript=TranscriptOut.model_validate(transcript, from_attributes=True)
        if transcript
        else None,
        summary=Summary.model_validate(summary.payload) if summary else None,
        insights=Insights.model_validate(insights.payload) if insights else None,
        model_id=summary.model_id if summary else None,
        artifact=Artifact.model_validate(artifact, from_attributes=True) if artifact else None,
        job=JobOut(**jobs.job_payload(job)) if job else None,
        silence_map=SilenceMap.model_validate(silence_map) if silence_map else None,
        effective_pacing=choices.pacing,
        based_on=choices.based_on,
        overrides=Overrides.model_validate(video.overrides_json or {}),
        render_jobs=[JobOut(**jobs.job_payload(row)) for row in render_jobs if row],
        paced_mp4=_rendered(paced_mp4),
        car_m4a=_rendered(car_m4a),
    )


def _newest_job(session: Session, video_id: str, kinds: tuple[str, ...]) -> Job | None:
    return session.scalar(
        select(Job)
        .where(Job.video_id == video_id, Job.kind.in_(kinds))
        .order_by(Job.created_at.desc())
        .limit(1)
    )


def _rendered(row: MediaArtifact | None) -> Rendered | None:
    return Rendered.model_validate(row, from_attributes=True) if row else None


@router.patch("/{video_id}")
def update_video(video_id: str, body: PatchIn, user: CurrentUser) -> VideoOut:
    """Correct the language. The choice is remembered for the channel's next videos."""
    with write_session() as session:
        video = own_video(session, video_id, user.id)
        if video.native_lang != body.native_lang and (
            transcript := session.get(Transcript, video_id)
        ):
            # "native" means a different script now, so the old version is dropped.
            transcript.scripts = {k: v for k, v in transcript.scripts.items() if k != "native"}
            analysis.index_text(session, video_id, "native", [])
        video.native_lang, video.indic_mode = body.native_lang, body.native_lang is not None
        video.indic_override = True
        if video.channel:
            preset = settings_resolver.match_preset(
                session, user.id, video.channel, video.channel_handle
            )
            if preset is None or "*" in preset.channel:
                # A pattern covers other channels too, so this one gets its own copy of it.
                preset = ChannelPreset(
                    user_id=user.id,
                    channel=video.channel,
                    name=video.channel,
                    keyterms=preset.keyterms if preset else [],
                    pacing=preset.pacing if preset else None,
                    focus=preset.focus if preset else "",
                    model_id=preset.model_id if preset else None,
                    engine=preset.engine if preset else None,
                )
                session.add(preset)
            preset.native_lang = body.native_lang
            if body.keyterms is not None:
                preset.keyterms = body.keyterms
    return get_video(video_id, user)


@router.delete("/{video_id}", status_code=204)
def delete_video(video_id: str, user: CurrentUser) -> None:
    with write_session() as session:
        video = own_video(session, video_id, user.id)
        if session.scalar(select(Job).where(Job.video_id == video_id, Job.status == "running")):
            raise LucidError(409, "busy", "Stop the running job first.")
        for job in session.scalars(
            select(Job).where(Job.video_id == video_id, Job.status == "queued")
        ):
            jobs.cancel(session, job)
        files = session.scalars(
            select(MediaArtifact.file_path).where(MediaArtifact.video_id == video_id)
        ).all()
        analysis.forget_derived(session, video_id)
        session.delete(video)
    root = get_settings().media_dir
    for file in files:
        (root / file).unlink(missing_ok=True)


# Paid text features -----------------------------------------------------------------------------


@router.post("/{video_id}/transcribe", status_code=202)
def transcribe_again(video_id: str, body: TranscribeIn, user: CurrentUser) -> IngestOut:
    video = load_video(video_id, user.id)
    with read_session() as session:
        has_media = media.source_artifact(session, video_id) is not None
        choices = settings_resolver.for_video(session, video)
    model = pick_model(user.id, body.model_id or choices.model_id)
    if not has_media and video.platform != "youtube":
        raise LucidError(
            422, "needs_upload", "Upload the video file first so Lucid can listen to it."
        )
    if not has_media:
        video = refresh_source(video)
    params, cost = pipeline.plan_job(
        user.id,
        pick_engine(body.engine, choices),
        video.platform,
        video.duration_sec,
        video.indic_mode,
        model,
        has_media,
        choices,
    )
    with write_session() as session:
        row = own_video(session, video_id, user.id)
        provider, agreed = params["engines"][0], body.confirmed_max_micro_usd
        job = jobs.enqueue(session, row, "transcribe", params, provider, cost, agreed)
    return IngestOut(video_id=video_id, job_id=job.id, duplicate=False)


@router.post("/{video_id}/analyze")
def analyze(video_id: str, body: AnalyzeIn, user: CurrentUser) -> AnalyzeOut:
    video = load_video(video_id, user.id)
    model = pick_model(user.id, body.model_id)
    result = AnalyzeOut(kind=body.kind, model_id=model.id)
    if body.kind == "comments":
        result.comments = _comments(user.id, video, model, body)
        return result

    variant = analysis.insight_variant(body.style, body.focus) if body.kind == "insights" else ""
    saved = (
        None if body.regenerate else analysis.latest(video_id, body.kind, variant, body.model_id)
    )
    if saved:
        payload, result.model_id = saved.payload, saved.model_id
    else:
        payload = _make(user.id, video, model, body)
    if body.kind == "insights":
        result.insights = Insights.model_validate(payload)
    else:
        result.summary = Summary.model_validate(payload)
    return result


def _make(user_id: str, video: Video, model: Model, body: AnalyzeIn) -> dict[str, Any]:
    transcript = analysis.transcript_prompt(analysis.get_transcript(video.id))
    overview = body.kind == "summary" or (body.style == "insightful" and not body.focus.strip())
    if overview:
        prompt, tokens = (
            analysis.overview_prompt(
                video.title, video.channel, transcript, analysis.overview_wishes(video)
            ),
            analysis.OVERVIEW_TOKENS + analysis.MARK_RESERVE,
        )
    else:
        prompt = analysis.insights_prompt(
            video.title, transcript, body.style, body.focus, analysis.insights_wishes(video)
        )
        tokens = analysis.INSIGHT_TOKENS + analysis.MARK_RESERVE
    cost = estimate(model, analysis.SYSTEM + prompt, tokens)
    with budget.paid(
        user_id, "analyze", model.provider, cost, body.confirmed_max_micro_usd
    ) as meter:
        if not overview:
            return analysis.make_insights(user_id, video, model, body.style, body.focus, meter)
        analysis.make_overview(user_id, video, model, meter)
    jobs.overview_written(video.id)
    saved = analysis.latest(
        video.id, body.kind, "" if body.kind == "summary" else "insightful", model.id
    )
    assert saved
    return saved.payload


def _comments(user_id: str, video: Video, model: Model, body: AnalyzeIn) -> Comments:
    found = read_comments(user_id, video)
    if found.status != "ok" or (found.tldr and not body.regenerate):
        return found
    cache = youtube.cached_comments(video.source_id)
    if cache is None:
        return found
    prompt = analysis.comments_prompt(cache.comments, analysis.comments_wishes(user_id))
    cost = estimate(model, analysis.SYSTEM + prompt, analysis.COMMENT_TOKENS)
    with budget.paid(
        user_id, "analyze", model.provider, cost, body.confirmed_max_micro_usd
    ) as meter:
        found.tldr = analysis.make_comments_tldr(user_id, video, model, cache, meter)["tldr"]
    return found


def read_comments(user_id: str, video: Video, refresh: bool = False) -> Comments:
    if video.platform == "x":
        return Comments(status="unsupported", message="Comments aren't available for X videos")
    if video.platform == "upload":
        return Comments(status="unsupported", message="Uploaded files don't have comments")
    try:
        cache = youtube.load_comments(video.source_id, find_key(user_id, "youtube"), refresh)
    except LucidError as error:
        return Comments(status="failed", message=error.message)
    if cache is None:
        return Comments(
            status="missing_key", message="Add a YouTube key in Settings to see comments."
        )
    if cache.disabled:
        return Comments(status="disabled", message="Comments are turned off for this video.")
    if not cache.comments:
        return Comments(status="empty", message="No comments yet.")
    tldr = analysis.latest(video.id, "comments", str(cache.fetched_at))
    return Comments(
        status="ok", comments=cache.comments, tldr=tldr.payload["tldr"] if tldr else None
    )


@router.get("/{video_id}/comments")
def get_comments(video_id: str, user: CurrentUser) -> Comments:
    return read_comments(user.id, load_video(video_id, user.id))


@router.post("/{video_id}/comments/refresh")
def refresh_comments(video_id: str, user: CurrentUser) -> Comments:
    video = load_video(video_id, user.id)
    if video.platform != "youtube":
        raise LucidError(422, "unsupported", "Comments aren't available for X videos")
    return read_comments(user.id, video, refresh=True)


@router.post("/{video_id}/transcript/script")
def transcript_script(video_id: str, body: ScriptIn, user: CurrentUser) -> ScriptOut:
    video = load_video(video_id, user.id)
    transcript = analysis.get_transcript(video_id)
    if body.script in transcript.scripts:
        return ScriptOut(script=body.script, lines=transcript.scripts[body.script])
    if not video.native_lang:
        raise LucidError(422, "not_indic", "Pick the talk's language first.")
    model = pick_model(user.id, body.model_id)
    cost = analysis.estimate_script(
        model, transcript.scripts["codemix"], body.script, video.native_lang
    )
    with budget.paid(
        user.id, "transcript/script", model.provider, cost, body.confirmed_max_micro_usd
    ) as meter:
        lines = analysis.make_script(user.id, video, model, body.script, meter)
    return ScriptOut(script=body.script, lines=lines)


@router.post("/{video_id}/ask")
def ask(video_id: str, body: AskIn, user: CurrentUser) -> AskOut:
    video = load_video(video_id, user.id)
    transcript = analysis.transcript_prompt(analysis.get_transcript(video_id))
    model = pick_model(user.id, body.model_id)
    prompt = analysis.SYSTEM + analysis.ask_prompt(video.title, transcript, body.question)
    cost = estimate(model, prompt, analysis.ANSWER_TOKENS)
    with budget.paid(user.id, "ask", model.provider, cost, body.confirmed_max_micro_usd) as meter:
        return AskOut.model_validate(analysis.ask(user.id, video, model, body.question, meter))
