"""Pacing settings and their limits. A video, a channel or the person can each set some of them."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field

FPS = 30
SAMPLE_RATE = 48_000
CHUNK_SEC = 300  # length of each separately encoded piece of video
CAR_BITRATE = "64k"
TARGET_LUFS = -16.0
LUFS_TOLERANCE = 1.0
TARGET_TP = -1.5  # aimed for; the finished file may reach MAX_TP
MAX_TP = -1.0
MIN_PAUSE_SEC = 0.15  # the shortest pause worth mapping: the lowest threshold a person can pick
LONG_PAUSE_SEC = 1.5  # what YouTube's own player can jump over without stuttering

PauseThreshold = Annotated[float, Field(ge=0.15, le=0.5)]
KeptBreath = Annotated[float, Field(ge=0.08, le=0.3)]
SpeechSpeed = Annotated[float, Field(ge=1, le=2)]
SilenceSpeed = Annotated[float, Field(ge=1.5, le=4)]
Moment = Annotated[float, Field(ge=0)]


class PacingConfig(BaseModel):
    pause_threshold_sec: PauseThreshold = 0.3
    kept_breath_sec: KeptBreath = 0.15
    speech_speed: SpeechSpeed = 1.25
    silence_speed: SilenceSpeed = Field(2.5, description="While playing live; files cut pauses")
    keep_music: bool = True
    chapter_start_sec: Moment | None = None
    chapter_end_sec: Moment | None = None


class PacingChange(BaseModel):
    """Only the settings that differ from the level below."""

    pause_threshold_sec: PauseThreshold | None = None
    kept_breath_sec: KeptBreath | None = None
    speech_speed: SpeechSpeed | None = None
    silence_speed: SilenceSpeed | None = None
    keep_music: bool | None = None
    chapter_start_sec: Moment | None = None
    chapter_end_sec: Moment | None = None
