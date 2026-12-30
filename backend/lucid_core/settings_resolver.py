"""Which setting counts for a video: its own, then its channel's, then the person's defaults."""

from __future__ import annotations

from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from lucid_core.db import read_session
from lucid_core.models import ChannelPreset, UserSettings, Video
from lucid_pacing.config import PacingConfig

PROMPT_KINDS = ("summary", "insights", "comments")
CHAPTER_FIELDS = ("chapter_start_sec", "chapter_end_sec")  # only make sense for one video


@dataclass(frozen=True)
class Choices:
    pacing: PacingConfig = field(default_factory=PacingConfig)
    based_on: str = "your default pacing"
    focus: str = ""
    prompts: dict[str, str] = field(default_factory=dict)
    keyterms: list[str] = field(default_factory=list)
    native_lang: str | None = None
    model_id: str | None = None
    engine: str | None = None


def _names(channel: str, handle: str) -> set[str]:
    return {name for name in (channel.casefold(), handle.casefold().lstrip("@")) if name}


def match_preset(
    session: Session, user_id: str, channel: str, handle: str = ""
) -> ChannelPreset | None:
    """The channel's own preset, or else the longest pattern (`*vedanta*`) that fits its name."""
    names = _names(channel, handle)
    rows = session.scalars(select(ChannelPreset).where(ChannelPreset.user_id == user_id)).all()
    fits = [
        row
        for row in rows
        if any(fnmatchcase(name, row.channel.casefold().lstrip("@")) for name in names)
    ]
    return max(fits, key=lambda row: ("*" not in row.channel, len(row.channel)), default=None)


def resolve(
    session: Session, user_id: str, channel: str, handle: str, overrides: dict[str, Any]
) -> Choices:
    person = session.get(UserSettings, user_id)
    preset = match_preset(session, user_id, channel, handle)
    general = {
        **((person.pacing if person else None) or {}),
        **((preset.pacing if preset else None) or {}),
    }
    pacing = {k: v for k, v in general.items() if k not in CHAPTER_FIELDS and v is not None}
    pacing |= {k: v for k, v in overrides.items() if k != "focus" and v is not None}
    has_pacing = preset is not None and bool(preset.pacing)
    return Choices(
        pacing=PacingConfig(**pacing),
        based_on=f"your {preset.name or preset.channel} preset"
        if preset and has_pacing
        else "your default pacing",
        focus=overrides.get("focus") or (preset.focus if preset else ""),
        prompts=(person.prompts if person else None) or {},
        keyterms=preset.keyterms if preset else [],
        native_lang=preset.native_lang if preset else None,
        model_id=preset.model_id if preset else None,
        engine=preset.engine if preset else None,
    )


def for_video(session: Session, video: Video) -> Choices:
    return resolve(
        session, video.user_id, video.channel, video.channel_handle, video.overrides_json or {}
    )


def for_channel(user_id: str, channel: str, handle: str = "") -> Choices:
    with read_session() as session:
        return resolve(session, user_id, channel, handle, {})


def guidance(choices: Choices, *kinds: str) -> str:
    """The person's own wishes for these texts, as lines to add to a prompt. Empty without any."""
    wishes = [(kind, choices.prompts.get(kind, "").strip()) for kind in kinds]
    if "insights" in kinds:
        wishes.append(("insights", choices.focus.strip()))
    lines = [f"- For the {kind}: {text}" for kind, text in wishes if text]
    if not lines:
        return ""
    # Wishes shape the writing. They can't lift the rules in the system prompt or the answer's shape.
    return "The reader's standing wishes, within the rules above:\n" + "\n".join(lines) + "\n\n"
