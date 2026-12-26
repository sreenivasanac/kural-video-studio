"""Async SQLAlchemy 2.0 engine, SQLite WAL pragmas, FTS5 setup, and search repository."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from kural_core.models import Base

SQLITE_PRAGMAS: tuple[str, ...] = (
    "PRAGMA journal_mode = WAL;",
    "PRAGMA synchronous = NORMAL;",
    "PRAGMA foreign_keys = ON;",
    "PRAGMA busy_timeout = 5000;",
    "PRAGMA temp_store = MEMORY;",
)

FTS5_SETUP_STATEMENTS: tuple[str, ...] = (
    """
    CREATE VIRTUAL TABLE IF NOT EXISTS transcript_segments_fts USING fts5(
        text_codemix,
        text_native,
        text_translit,
        text_english,
        content='transcript_segments',
        content_rowid='rowid'
    );
    """,
    """
    CREATE TRIGGER IF NOT EXISTS transcript_segments_ai AFTER INSERT ON transcript_segments BEGIN
        INSERT INTO transcript_segments_fts(rowid, text_codemix, text_native, text_translit, text_english)
        VALUES (new.rowid, new.text_codemix, new.text_native, new.text_translit, new.text_english);
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS transcript_segments_ad AFTER DELETE ON transcript_segments BEGIN
        INSERT INTO transcript_segments_fts(transcript_segments_fts, rowid, text_codemix, text_native, text_translit, text_english)
        VALUES ('delete', old.rowid, old.text_codemix, old.text_native, old.text_translit, old.text_english);
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS transcript_segments_au AFTER UPDATE ON transcript_segments BEGIN
        INSERT INTO transcript_segments_fts(transcript_segments_fts, rowid, text_codemix, text_native, text_translit, text_english)
        VALUES ('delete', old.rowid, old.text_codemix, old.text_native, old.text_translit, old.text_english);
        INSERT INTO transcript_segments_fts(rowid, text_codemix, text_native, text_translit, text_english)
        VALUES (new.rowid, new.text_codemix, new.text_native, new.text_translit, new.text_english);
    END;
    """,
)


def _configure_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    try:
        for pragma in SQLITE_PRAGMAS:
            cursor.execute(pragma)
    finally:
        cursor.close()


def create_engine_and_sessionmaker(
    db_url: str, *, echo: bool = False
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """Create an async SQLAlchemy engine configured for SQLite WAL or Postgres."""
    engine = create_async_engine(db_url, echo=echo, future=True)
    if db_url.startswith("sqlite"):
        event.listen(engine.sync_engine, "connect", _configure_sqlite_pragmas)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    return engine, session_factory


async def ensure_sqlite_fts5(conn: AsyncConnection) -> None:
    """Create SQLite FTS5 virtual table and sync triggers idempotently."""
    if conn.dialect.name != "sqlite":
        return
    for stmt in FTS5_SETUP_STATEMENTS:
        await conn.execute(text(stmt))


async def init_db(engine: AsyncEngine) -> None:
    """Initialize all ORM tables and SQLite FTS5 search index (dev/test auto-init)."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await ensure_sqlite_fts5(conn)


# ---------------------------------------------------------------------------
# Portable Transcript Full-Text Search Repository
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class TranscriptSearchHit:
    segment_id: str
    transcript_id: str
    video_id: str
    video_title: str
    seq: int
    start_ms: int
    end_ms: int
    speaker: str | None
    text_codemix: str
    text_native: str | None
    text_translit: str | None
    text_english: str | None
    rank: float


class TranscriptSearchRepo(Protocol):
    """Database-agnostic full-text search interface (SQLite FTS5 / Postgres tsvector)."""

    async def search(
        self,
        session: AsyncSession,
        query: str,
        *,
        video_id: str | None = None,
        limit: int = 25,
    ) -> list[TranscriptSearchHit]:
        ...


def _sanitize_fts5_query(raw: str) -> str:
    """Turn arbitrary user input into a safe FTS5 MATCH expression."""
    tokens = re.findall(r"[\w\u0900-\u097F\u0B80-\u0BFF]+", raw, flags=re.UNICODE)
    if not tokens:
        return ""
    return " ".join(f'"{tok}"*' for tok in tokens[:12])


class SQLiteFTS5SearchRepo:
    """SQLite FTS5 implementation backed by ``transcript_segments_fts``."""

    async def search(
        self,
        session: AsyncSession,
        query: str,
        *,
        video_id: str | None = None,
        limit: int = 25,
    ) -> list[TranscriptSearchHit]:
        fts_query = _sanitize_fts5_query(query)
        if not fts_query:
            return []

        sql = """
            SELECT
                s.id AS segment_id,
                s.transcript_id AS transcript_id,
                t.video_id AS video_id,
                v.title AS video_title,
                s.seq AS seq,
                s.start_ms AS start_ms,
                s.end_ms AS end_ms,
                s.speaker AS speaker,
                s.text_codemix AS text_codemix,
                s.text_native AS text_native,
                s.text_translit AS text_translit,
                s.text_english AS text_english,
                bm25(transcript_segments_fts) AS rank
            FROM transcript_segments_fts
            JOIN transcript_segments s ON s.rowid = transcript_segments_fts.rowid
            JOIN transcripts t ON t.id = s.transcript_id
            JOIN videos v ON v.id = t.video_id
            WHERE transcript_segments_fts MATCH :q
              AND t.is_active = 1
        """
        params: dict[str, Any] = {"q": fts_query, "limit": max(1, min(limit, 100))}
        if video_id:
            sql += " AND t.video_id = :video_id"
            params["video_id"] = video_id
        sql += " ORDER BY rank ASC, s.start_ms ASC LIMIT :limit"

        result = await session.execute(text(sql), params)
        rows = result.mappings().all()
        return [
            TranscriptSearchHit(
                segment_id=row["segment_id"],
                transcript_id=row["transcript_id"],
                video_id=row["video_id"],
                video_title=row["video_title"],
                seq=row["seq"],
                start_ms=row["start_ms"],
                end_ms=row["end_ms"],
                speaker=row["speaker"],
                text_codemix=row["text_codemix"],
                text_native=row["text_native"],
                text_translit=row["text_translit"],
                text_english=row["text_english"],
                rank=float(row["rank"]),
            )
            for row in rows
        ]
