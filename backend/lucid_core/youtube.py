"""YouTube oEmbed and Data API v3. API data is kept for at most 30 days (Developer Policies III.E.4)."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy.dialects.sqlite import insert

from lucid_core import http
from lucid_core.config import get_settings
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError
from lucid_core.models import CommentsCache, now

API = "https://www.googleapis.com/youtube/v3"
OEMBED = "https://www.youtube.com/oembed"
COMMENT_COUNT = 40


@dataclass
class VideoInfo:
    title: str
    channel: str = ""
    handle: str = ""  # @name
    description: str = ""
    duration_sec: int = 0
    embeddable: bool = True
    from_api: bool = False


def ttl() -> int:
    return get_settings().comments_ttl_days * 86400


def parse_duration(iso: str) -> int:
    match = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso)
    days, hours, minutes, seconds = (int(g or 0) for g in match.groups()) if match else (0, 0, 0, 0)
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def oembed(url: str) -> VideoInfo | None:
    """Title and channel without a key. None when YouTube won't describe it (private, no embed)."""
    try:
        data = http.request(
            "youtube", "GET", OEMBED, params={"url": url, "format": "json"}, timeout=10
        ).json()
    except (LucidError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("title"), str):
        return None
    # author_url is https://www.youtube.com/@name, or /channel/UC… for a channel without a handle.
    handle = str(data.get("author_url") or "").rpartition("/")[2]
    return VideoInfo(
        title=data["title"],
        channel=str(data.get("author_name") or ""),
        handle=handle if handle.startswith("@") else "",
    )


def unlisted() -> LucidError:
    """Someone chose not to publish this link, so it isn't passed on to a model provider."""
    return LucidError(422, "unlisted", "This video is unlisted, and Lucid only opens public links.")


def video_details(source_id: str, key: str) -> VideoInfo:
    """videos.list, turning private, deleted, restricted and unfinished videos into clear errors."""
    reply = http.request(
        "youtube",
        "GET",
        f"{API}/videos",
        headers={"x-goog-api-key": key},
        timeout=15,
        params={"part": "snippet,contentDetails,status", "id": source_id},
    ).json()
    if not reply.get("items"):
        raise LucidError(422, "deleted", "This video is private or no longer available.")
    item = reply["items"][0]
    snippet, details, status = item["snippet"], item["contentDetails"], item["status"]
    if status.get("privacyStatus") == "private":
        raise LucidError(422, "private", "This video is private.")
    if status.get("privacyStatus") == "unlisted":
        raise unlisted()
    if details.get("contentRating", {}).get("ytRating") == "ytAgeRestricted":
        raise LucidError(
            422, "age_restricted", "This video is age-restricted, so it can't be opened here."
        )
    duration = parse_duration(details.get("duration", ""))
    # Without a length there is no honest price to show, so nothing may start.
    if snippet.get("liveBroadcastContent", "none") != "none" or not duration:
        raise LucidError(422, "not_ready", "This live stream hasn't finished yet.")
    return VideoInfo(
        title=snippet["title"],
        channel=snippet.get("channelTitle", ""),
        description=snippet.get("description", "")[:4000],
        duration_sec=duration,
        embeddable=status.get("embeddable", True),
        from_api=True,
    )


def fetch_comments(source_id: str, key: str) -> tuple[list[dict[str, Any]], bool]:
    """Top comments and whether comments are turned off."""
    url = f"{API}/commentThreads"
    params = {
        "part": "snippet",
        "videoId": source_id,
        "order": "relevance",
        "maxResults": COMMENT_COUNT,
        "textFormat": "plainText",
    }
    try:
        with http.client(15) as client:
            reply = client.get(url, params=params, headers={"x-goog-api-key": key})
    except httpx.HTTPError as error:
        raise LucidError(502, "provider_failed", "Couldn't reach YouTube.") from error
    if reply.status_code == 403 and "commentsDisabled" in reply.text:
        return [], True
    if reply.status_code >= 400:
        raise http.provider_error("youtube", reply.status_code, reply.text)
    comments = []
    for item in reply.json().get("items", []):
        top = item["snippet"]["topLevelComment"]["snippet"]
        comments.append(
            {
                "author": top.get("authorDisplayName", ""),
                "avatar": top.get("authorProfileImageUrl"),
                "likes": top.get("likeCount", 0),
                "text": html.unescape(top.get("textDisplay", "")),
                "published_at": top.get("publishedAt"),
            }
        )
    return comments, False


def cached_comments(source_id: str) -> CommentsCache | None:
    with read_session() as session:
        row = session.get(CommentsCache, source_id)
    return row if row and row.expires_at > now() else None


def load_comments(source_id: str, key: str | None, refresh: bool = False) -> CommentsCache | None:
    """Cached comments, fetching when missing, expired or asked to. None without a YouTube key."""
    row = cached_comments(source_id)
    if (row and not refresh) or not key:
        return row
    comments, disabled = fetch_comments(source_id, key)
    values = {
        "comments": comments,
        "disabled": disabled,
        "tldr": None,
        "fetched_at": now(),
        "expires_at": now() + ttl(),
    }
    with write_session() as session:
        session.execute(
            insert(CommentsCache)
            .values(source_id=source_id, **values)
            .on_conflict_do_update(index_elements=["source_id"], set_=values)
        )
    return cached_comments(source_id)
