"""Private podcast RSS 2.0 + iTunes XML feed with SHA-256 token verification & HTTP 206 byte ranges."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from kural_api.deps import get_app_settings, get_db_session, hash_secret_token
from kural_core.config import AppSettings
from kural_core.models import RenderJob, User, Video

router = APIRouter(tags=["rss"])

_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")
_CHUNK_SIZE = 65_536


def _resolve_media_path(output_path: str | None, media_root: Path) -> Path:
    if not output_path:
        raise HTTPException(status_code=404, detail="Rendered media artifact not available.")
    root = media_root.resolve()
    candidate = Path(output_path)
    full = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
    if not full.is_relative_to(root):
        raise HTTPException(status_code=403, detail="Media path escapes allowed media root.")
    if not full.exists() or not full.is_file():
        raise HTTPException(status_code=404, detail="Media artifact missing on disk.")
    return full


async def _iter_file_range(path: Path, start: int, length: int) -> AsyncIterator[bytes]:
    remaining = length
    with path.open("rb") as fh:
        fh.seek(start)
        while remaining > 0:
            to_read = min(_CHUNK_SIZE, remaining)
            chunk = fh.read(to_read)
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


def stream_file_with_range(
    file_path: Path,
    request: Request,
    *,
    media_type: str = "audio/mp4",
    download_filename: str | None = None,
) -> Response:
    """Serve a local media file with RFC 9110 single byte-range (HTTP 206 / 416) & HEAD support."""
    file_size = file_path.stat().st_size
    base_headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, max-age=3600",
    }
    if download_filename:
        safe_name = download_filename.replace('"', "")
        base_headers["Content-Disposition"] = f'inline; filename="{safe_name}"'

    range_header = request.headers.get("range", "").strip()
    if request.method == "HEAD":
        headers = {**base_headers, "Content-Length": str(file_size), "Content-Type": media_type}
        return Response(status_code=200, headers=headers)

    if not range_header:
        headers = {**base_headers, "Content-Length": str(file_size)}
        return StreamingResponse(
            _iter_file_range(file_path, 0, file_size),
            status_code=200,
            media_type=media_type,
            headers=headers,
        )

    match = _RANGE_RE.match(range_header)
    if not match:
        return Response(
            status_code=416,
            headers={**base_headers, "Content-Range": f"bytes */{file_size}"},
        )
    start_s, end_s = match.group(1), match.group(2)
    if not start_s and not end_s:
        return Response(
            status_code=416,
            headers={**base_headers, "Content-Range": f"bytes */{file_size}"},
        )
    if file_size == 0:
        return Response(
            status_code=416,
            headers={**base_headers, "Content-Range": "bytes */0"},
        )

    if start_s == "":
        # Suffix byte range: bytes=-N
        suffix = int(end_s)
        if suffix <= 0:
            return Response(
                status_code=416,
                headers={**base_headers, "Content-Range": f"bytes */{file_size}"},
            )
        start = max(0, file_size - suffix)
        end = file_size - 1
    else:
        start = int(start_s)
        end = int(end_s) if end_s else file_size - 1
        end = min(end, file_size - 1)

    if start >= file_size or start > end:
        return Response(
            status_code=416,
            headers={**base_headers, "Content-Range": f"bytes */{file_size}"},
        )

    content_len = (end - start) + 1
    headers = {
        **base_headers,
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Content-Length": str(content_len),
    }
    return StreamingResponse(
        _iter_file_range(file_path, start, content_len),
        status_code=206,
        media_type=media_type,
        headers=headers,
    )


@router.get("/rss/{token}/feed.xml")
async def private_rss_feed(
    token: str,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    token_hash = hash_secret_token(token)
    owner = await session.scalar(select(User).where(User.rss_token_hash == token_hash))
    if owner is None:
        raise HTTPException(status_code=404, detail="RSS feed not found.")

    rows = (
        await session.execute(
            select(RenderJob, Video)
            .join(Video, Video.id == RenderJob.video_id)
            .where(RenderJob.in_rss_feed.is_(True), RenderJob.status == "completed")
            .order_by(RenderJob.completed_at.desc())
            .limit(100)
        )
    ).all()

    base_url = str(request.base_url).rstrip("/")
    items_xml: list[str] = []
    for job, video in rows:
        pub_date = format_datetime(job.completed_at or job.created_at)
        enclosure_url = f"{base_url}/rss/{token}/media/{job.id}.m4a"
        byte_len = job.output_bytes or 0
        dur_sec = job.output_duration_sec or video.duration_sec or 0
        items_xml.append(
            f"""    <item>
      <title>{escape(video.title)}</title>
      <guid isPermaLink="false">{escape(job.id)}</guid>
      <pubDate>{escape(pub_date)}</pubDate>
      <description>{escape(video.source_url)}</description>
      <enclosure url="{escape(enclosure_url)}" length="{byte_len}" type="audio/mp4" />
      <itunes:duration>{dur_sec}</itunes:duration>
    </item>"""
        )

    xml_body = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">\n'
        "  <channel>\n"
        "    <title>Kural Video Studio — Private Car Feed</title>\n"
        f"    <link>{escape(base_url)}</link>\n"
        "    <description>Breath-safe smart-paced Car M4A discourses from Kural Video Studio.</description>\n"
        "    <language>en-us</language>\n"
        "    <itunes:explicit>false</itunes:explicit>\n"
        + ("\n".join(items_xml) + "\n" if items_xml else "")
        + "  </channel>\n"
        "</rss>\n"
    )
    return Response(content=xml_body, media_type="application/rss+xml; charset=utf-8")


@router.get("/rss/{token}/media/{job_id}.m4a")
@router.head("/rss/{token}/media/{job_id}.m4a", include_in_schema=False)
async def private_rss_media(
    token: str,
    job_id: str,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    settings: AppSettings = Depends(get_app_settings),
) -> Response:
    token_hash = hash_secret_token(token)
    owner = await session.scalar(select(User).where(User.rss_token_hash == token_hash))
    if owner is None:
        raise HTTPException(status_code=404, detail="RSS media not found.")

    job = await session.get(RenderJob, job_id)
    if job is None or not job.in_rss_feed or job.status != "completed":
        raise HTTPException(status_code=404, detail="RSS episode not found.")

    media_path = _resolve_media_path(job.output_path, settings.media_path)
    return stream_file_with_range(
        media_path,
        request,
        media_type="audio/mp4",
        download_filename=f"{job.id}.m4a",
    )
