"""Turn any pasted YouTube or X link into one canonical source."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

from lucid_core.errors import LucidError

YOUTUBE_HOSTS = {"youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com"}
X_HOSTS = {"x.com", "mobile.x.com", "twitter.com", "mobile.twitter.com"}
_YOUTUBE_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_X_STATUS = re.compile(r"/(?:i/web|i|(\w{1,15}))/status/(\d{1,20})(?:/.*)?")


@dataclass(frozen=True)
class SourceRef:
    platform: str  # youtube | x
    source_id: str
    url: str


def parse_source_url(raw: str) -> SourceRef:
    url = raw.strip()
    unsupported = LucidError(
        422, "unsupported_url", "Paste a link to one YouTube video or one X post with a video."
    )
    if not url or re.search(r"\s", url):
        raise unsupported
    if "://" not in url:
        url = "https://" + url
    try:
        parts = urlparse(url)
        host = (parts.hostname or "").removeprefix("www.")
    except ValueError:
        raise unsupported from None
    if parts.scheme not in ("http", "https"):
        raise unsupported

    if host == "youtu.be" or host in YOUTUBE_HOSTS:
        path = [p for p in parts.path.split("/") if p]
        candidate = ""
        if host == "youtu.be":
            candidate = path[0] if path else ""
        elif path == ["watch"]:
            candidate = parse_qs(parts.query).get("v", [""])[0]
        elif len(path) >= 2 and path[0] in ("shorts", "live", "embed"):
            candidate = path[1]
        if _YOUTUBE_ID.fullmatch(candidate):
            return SourceRef("youtube", candidate, f"https://www.youtube.com/watch?v={candidate}")

    if host in X_HOSTS and (match := _X_STATUS.fullmatch(parts.path)):
        handle, post_id = match.groups()
        return SourceRef("x", post_id, f"https://x.com/{handle or 'i'}/status/{post_id}")

    raise unsupported
