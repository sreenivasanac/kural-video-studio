"""Response shapes shared by several routes. The web app's types are generated from these."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from lucid_pacing.config import PacingChange, PacingConfig

Lang = Literal["ta", "hi", "sa"]
Script = Literal["codemix", "native", "translit", "english"]
Style = Literal["insightful", "actionable", "study"]
Engine = Literal["auto", "captions", "gemini", "sarvam"]
Platform = Literal["youtube", "x", "upload"]


class Span(BaseModel):
    text: str
    kind: Literal["plain", "key", "quote"]


class Point(BaseModel):
    spans: list[Span]
    start: int
    question: str


class Group(BaseModel):
    heading: str
    points: list[Point]


class Insights(BaseModel):
    groups: list[Group]


class SummaryRow(BaseModel):
    start: int
    text: str


class Chapter(BaseModel):
    start: int
    title: str


class Summary(BaseModel):
    tldr: str
    summary: list[SummaryRow]
    chapters: list[Chapter]


class Comment(BaseModel):
    author: str
    avatar: str | None = None
    likes: int
    text: str
    published_at: str | None = None


class Comments(BaseModel):
    status: Literal["ok", "disabled", "empty", "missing_key", "unsupported", "failed"]
    message: str | None = None
    comments: list[Comment] = []
    tldr: str | None = None


class Segment(BaseModel):
    start: float
    end: float


class TranscriptOut(BaseModel):
    engine: str
    language_code: str | None
    timestamps_approx: bool
    segments: list[Segment]
    scripts: dict[str, list[str]]


class Bar(BaseModel):
    level: int
    pause: bool


class Waveform(BaseModel):
    source: Literal["audio"]
    bars: list[Bar]


class Artifact(BaseModel):
    id: str
    kind: Literal["video", "audio"]
    mime_type: str
    duration_ms: int


class Rendered(BaseModel):
    """A faster MP4 or car audio file made from the talk."""

    id: str
    mime_type: str
    size_bytes: int
    duration_ms: int
    pinned: bool
    lufs: float | None
    true_peak_dbtp: float | None
    pacing: PacingConfig = Field(validation_alias="pacing_json")


class SilenceMap(BaseModel):
    source: Literal["vad", "transcript"]
    music_analyzed: bool = Field(description="False when only the words' times were known")
    min_pause_sec: float
    pauses: list[tuple[int, int]] = Field(description="[start, end] in ms")
    protected: list[tuple[int, int]] = Field(description="Music and chanting, in ms")


class MapSegment(BaseModel):
    src_start_ms: float
    src_end_ms: float
    out_start_ms: float
    out_end_ms: float
    rate: float


class TimeMap(BaseModel):
    source_duration_ms: int
    output_duration_ms: int
    segments: list[MapSegment]


class Overrides(PacingChange):
    focus: str | None = Field(None, max_length=300)


class JobOut(BaseModel):
    job_id: str
    video_id: str
    kind: str
    status: Literal["queued", "running", "done", "failed", "cancelled"]
    progress: int
    label: str
    eta_sec: int | None = None
    error_code: str | None
    error_message: str | None


class VideoCard(BaseModel):
    id: str
    platform: Platform
    source_id: str
    source_url: str | None
    title: str
    channel: str
    duration_sec: int
    status: Literal["queued", "working", "ready", "failed"]
    created_at: int
    match: str | None = Field(None, description="Transcript line that matched the search")
    match_script: Script | None = Field(None, description="The script that line is written in")


class VideoOut(VideoCard):
    embeddable: bool
    indic_mode: bool
    native_lang: Lang | None
    indic_override: bool
    error_code: str | None
    error_message: str | None
    waveform: Waveform | None
    transcript: TranscriptOut | None
    summary: Summary | None
    insights: Insights | None
    model_id: str | None
    artifact: Artifact | None
    job: JobOut | None
    silence_map: SilenceMap | None
    effective_pacing: PacingConfig
    based_on: str = Field(description='Where those settings come from: "your default pacing"')
    overrides: Overrides
    render_jobs: list[JobOut] = Field(description="The newest job of each kind of render")
    paced_mp4: Rendered | None
    car_m4a: Rendered | None


class ErrorDetail(BaseModel):
    code: str
    message: str
    estimated_micro_usd: int | None = None
    spent_micro_usd: int | None = None
    cap_micro_usd: int | None = None
    provider: str | None = None
    video_id: str | None = None
    job_id: str | None = None
    retry_after: int | None = None


class ErrorOut(BaseModel):
    detail: ErrorDetail
