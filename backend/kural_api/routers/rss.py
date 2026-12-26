"""Private podcast RSS 2.0 + iTunes XML feed stub with SHA-256 token verification."""

from __future__ import annotations

from email.utils import format_datetime
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from kural_api.deps import get_db_session, hash_secret_token
from kural_core.models import RenderJob, User, Video

router = APIRouter(tags=["rss"])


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
