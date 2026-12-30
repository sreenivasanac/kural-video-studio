"""The private podcast feed. Podcast apps can't sign in, so the token in the address is the key."""

from __future__ import annotations

import re

from fastapi import APIRouter, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from lucid_api.security import BrowserSession
from lucid_core import media, rss
from lucid_core.db import read_session
from lucid_core.errors import LucidError, not_found
from lucid_core.models import MediaArtifact, RssFeed

router = APIRouter(tags=["rss"])
PRIVATE = {"Cache-Control": "private, no-store"}


class FeedOut(BaseModel):
    available: bool
    reason: str | None = Field(None, description="Why there is no feed")
    feed_url: str | None = None
    episode_count: int
    rotated_at: int | None = None


@router.get("/api/rss")
def read_feed(principal: BrowserSession) -> FeedOut:
    user = principal.user
    count = len(rss.episodes(user.id))
    try:
        url = rss.link(user.id)
    except LucidError as error:
        return FeedOut(available=False, reason=error.message, episode_count=count)
    with read_session() as session:
        row = session.get_one(RssFeed, user.id)
    return FeedOut(available=True, feed_url=url, episode_count=count, rotated_at=row.rotated_at)


@router.post("/api/rss/rotate")
def rotate(principal: BrowserSession) -> FeedOut:
    """Make a new link. The old feed and its episode links stop working at once."""
    rss.new_link(principal.user.id)
    return read_feed(principal)


def _owner(token: str) -> str:
    owner = rss.owner_of(token)
    if owner is None:
        raise not_found("Feed")
    return owner


@router.head("/rss/{token}.xml", include_in_schema=False)
@router.get("/rss/{token}.xml", include_in_schema=False)
def feed(token: str, request: Request) -> Response:
    body = rss.feed_xml(_owner(token), token)
    headers = {**PRIVATE, "Accept-Ranges": "bytes"}
    status = 200
    asked = re.fullmatch(r"bytes=(\d*)-(\d*)", request.headers.get("range", ""))
    # The feed may have changed since the first part, so "If-Range" gets all of it.
    if asked and any(asked.groups()) and "if-range" not in request.headers:
        first, last = asked.groups()
        size = len(body)
        start = int(first) if first else max(0, size - int(last))
        end = min(int(last), size - 1) if first and last else size - 1
        if start > end:
            return Response(
                status_code=416, headers={**headers, "Content-Range": f"bytes */{size}"}
            )
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        status, body = 206, body[start : end + 1]
    return Response(body, status, headers, "application/rss+xml; charset=utf-8")


@router.head("/rss/{token}/media/{artifact_id}.m4a", include_in_schema=False)
@router.get("/rss/{token}/media/{artifact_id}.m4a", include_in_schema=False)
def episode(token: str, artifact_id: str) -> FileResponse:
    owner = _owner(token)
    with read_session() as session:
        row = session.get(MediaArtifact, artifact_id)
    if row is None or row.user_id != owner or row.kind != "car_m4a" or not row.pinned:
        raise not_found("Episode")
    media.touch(row)
    return FileResponse(media.artifact_path(row), media_type="audio/mp4", headers=PRIVATE)
