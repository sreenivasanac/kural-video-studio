"""Channel presets: settings for every talk of a channel."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from lucid_api.schemas import Engine, Lang
from lucid_api.security import CurrentUser
from lucid_core import llm
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError, not_found
from lucid_core.models import ChannelPreset
from lucid_core.settings_resolver import CHAPTER_FIELDS
from lucid_pacing.config import PacingChange

router = APIRouter(prefix="/api/presets", tags=["presets"])


class PresetIn(BaseModel):
    name: str = Field("", max_length=100, description="Empty shows the handle")
    handle: str = Field(
        min_length=1,
        max_length=100,
        pattern=r"[^\s*]",
        description="The channel's @handle or name. * stands for anything: *vedanta*",
    )
    native_lang: Lang | None = None
    keyterms: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field([], max_length=50)
    pacing: PacingChange | None = Field(
        None, description="Only the settings that differ from your default pacing"
    )
    focus: str = Field("", max_length=300)
    model_id: str | None = None
    engine: Engine | None = None


class PresetOut(PresetIn):
    id: str


def _out(row: ChannelPreset) -> PresetOut:
    return PresetOut(
        id=row.id,
        name=row.name or row.channel,
        handle=row.channel,
        native_lang=row.native_lang,
        keyterms=row.keyterms,
        pacing=PacingChange(**row.pacing) if row.pacing else None,
        focus=row.focus,
        model_id=row.model_id,
        engine=row.engine,
    )


def _own(session: Session, preset_id: str, user_id: str) -> ChannelPreset:
    row = session.get(ChannelPreset, preset_id)
    if row is None or row.user_id != user_id:
        raise not_found("Channel preset")
    return row


def _write(session: Session, row: ChannelPreset, body: PresetIn) -> None:
    handle = body.handle.strip()
    taken = session.scalars(
        select(ChannelPreset.channel).where(
            ChannelPreset.user_id == row.user_id, ChannelPreset.id != row.id
        )
    )
    if handle.casefold() in (name.casefold() for name in taken):
        raise LucidError(409, "duplicate", "You already have a preset for that channel.")
    if body.model_id:
        llm.find_model(body.model_id)
    row.channel, row.name = handle, body.name.strip()
    row.native_lang, row.keyterms, row.focus = body.native_lang, body.keyterms, body.focus
    # Only what was chosen: a value filled in here would hide the person's own default.
    own = (
        body.pacing.model_dump(exclude_none=True, exclude=set(CHAPTER_FIELDS))
        if body.pacing
        else {}
    )
    row.pacing = own or None
    row.model_id, row.engine = body.model_id, body.engine if body.engine != "auto" else None


@router.get("")
def list_presets(user: CurrentUser) -> list[PresetOut]:
    with read_session() as session:
        rows = session.scalars(select(ChannelPreset).where(ChannelPreset.user_id == user.id)).all()
    return sorted(map(_out, rows), key=lambda preset: preset.name.casefold())


@router.post("", status_code=201)
def add_preset(body: PresetIn, user: CurrentUser) -> PresetOut:
    with write_session() as session:
        row = ChannelPreset(user_id=user.id)
        _write(session, row, body)
        session.add(row)
    return _out(row)


@router.patch("/{preset_id}")
def change_preset(preset_id: str, body: PresetIn, user: CurrentUser) -> PresetOut:
    with write_session() as session:
        row = _own(session, preset_id, user.id)
        _write(session, row, body)
    return _out(row)


@router.delete("/{preset_id}", status_code=204)
def delete_preset(preset_id: str, user: CurrentUser) -> None:
    with write_session() as session:
        session.delete(_own(session, preset_id, user.id))
