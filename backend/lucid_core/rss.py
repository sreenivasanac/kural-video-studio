"""The private podcast feed. Its address is the only key, so the token is never stored readable or
logged: a hash finds the feed, and an encrypted copy lets the owner see the link again."""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
from email.utils import formatdate
from xml.etree import ElementTree as ET

from sqlalchemy import select

from lucid_core import analysis
from lucid_core.config import APP_NAME, get_settings
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError
from lucid_core.models import MediaArtifact, RssFeed, Video, now
from lucid_core.vault import Sealed, Vault, VaultError

log = logging.getLogger("lucid.rss")

ITUNES = "http://www.itunes.com/dtds/podcast-1.0.dtd"
ET.register_namespace("itunes", ITUNES)
NO_VAULT = "Set LUCID_VAULT_KEY to turn on your Private Podcast RSS feed."
# Characters XML 1.0 can't hold, even escaped.
_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _context(user_id: str) -> str:
    return f"{user_id}:rss"


def new_link(user_id: str) -> None:
    """Make a feed link. An earlier one stops working at once, episodes included."""
    token = secrets.token_urlsafe(32)
    try:
        sealed = Vault.from_settings(get_settings()).encrypt(token, context=_context(user_id))
    except VaultError as error:
        raise LucidError(503, "vault_missing", NO_VAULT) from error
    with write_session() as session:
        row = session.get(RssFeed, user_id)
        if row is None:
            row = RssFeed(user_id=user_id)
            session.add(row)
        else:
            row.rotated_at = now()
        row.token_hash, row.key_version = _hash(token), sealed.key_version
        row.nonce, row.ciphertext = sealed.nonce, sealed.ciphertext


def ensure_feed(user_id: str) -> None:
    """Best effort: car audio is worth having without a feed."""
    with read_session() as session:
        if session.get(RssFeed, user_id):
            return
    token = secrets.token_urlsafe(32)
    try:
        sealed = Vault.from_settings(get_settings()).encrypt(token, context=_context(user_id))
    except VaultError as error:
        log.info("No podcast feed: %s", error)
        return
    with write_session() as session:
        if session.get(RssFeed, user_id) is None:
            session.add(
                RssFeed(
                    user_id=user_id,
                    token_hash=_hash(token),
                    key_version=sealed.key_version,
                    nonce=sealed.nonce,
                    ciphertext=sealed.ciphertext,
                )
            )


def link(user_id: str) -> str | None:
    """The feed's address, made on first use. Raises when there is no key to store it with."""
    ensure_feed(user_id)
    with read_session() as session:
        row = session.get(RssFeed, user_id)
    if row is None:
        raise LucidError(503, "vault_missing", NO_VAULT)
    sealed = Sealed(row.key_version, row.nonce, row.ciphertext)
    try:
        token = Vault.from_settings(get_settings()).decrypt(sealed, context=_context(user_id))
    except VaultError as error:
        raise LucidError(
            503, "vault_missing", "Your feed link can't be read with the current LUCID_VAULT_KEY. "
            "Make a new link.",
        ) from error  # fmt: skip
    return f"{_origin()}/rss/{token}.xml"


def owner_of(token: str) -> str | None:
    with read_session() as session:
        return session.scalar(select(RssFeed.user_id).where(RssFeed.token_hash == _hash(token)))


def _origin() -> str:
    return get_settings().public_origin.rstrip("/")


def episodes(user_id: str) -> list[tuple[MediaArtifact, Video]]:
    """What the feed holds, newest first."""
    with read_session() as session:
        rows = session.execute(
            select(MediaArtifact, Video)
            .join(Video, Video.id == MediaArtifact.video_id)
            .where(
                MediaArtifact.user_id == user_id,
                MediaArtifact.kind == "car_m4a",
                MediaArtifact.pinned.is_(True),
            )
            .order_by(MediaArtifact.created_at.desc())
        ).all()
    return [(artifact, video) for artifact, video in rows]


def _add(parent: ET.Element, name: str, text: str = "", **attributes: str) -> ET.Element:
    element = ET.SubElement(parent, name, attributes)
    element.text = _NOT_XML.sub("", text) or None
    return element


def feed_xml(user_id: str, token: str) -> bytes:
    itunes = lambda name: f"{{{ITUNES}}}{name}"  # noqa: E731
    root = ET.Element("rss", version="2.0")
    channel = ET.SubElement(root, "channel")
    _add(channel, "title", f"{APP_NAME} Car Audio")
    _add(channel, "link", _origin())
    _add(channel, "description", f"Talks you rendered for listening in {APP_NAME}. Private.")
    _add(channel, "language", "en")
    _add(channel, itunes("author"), APP_NAME)
    _add(channel, itunes("image"), href=f"{_origin()}/icon-512.png")
    _add(channel, itunes("category")).set("text", "Education")
    _add(channel, itunes("explicit"), "false")
    _add(channel, itunes("block"), "Yes")  # keeps it out of podcast directories
    for artifact, video in episodes(user_id):
        summary = analysis.latest(video.id, "summary", "")
        item = ET.SubElement(channel, "item")
        _add(item, "title", video.title)
        _add(item, "description", summary.payload["tldr"] if summary else video.channel)
        _add(item, itunes("author"), video.channel or APP_NAME)
        _add(item, "guid", artifact.id, isPermaLink="false")
        _add(item, "pubDate", formatdate(artifact.created_at, usegmt=True))
        _add(item, itunes("duration"), str(round(artifact.duration_ms / 1000)))
        _add(
            item, "enclosure", url=f"{_origin()}/rss/{token}/media/{artifact.id}.m4a",
            length=str(artifact.size_bytes), type="audio/mp4",
        )  # fmt: skip
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


class HideTokens(logging.Filter):
    """Blanks feed tokens in the web server's access log."""

    _token = re.compile(r"(/rss/)[^/\s?\"]+?(?=\.xml|/|\?|\"|\s|$)", re.IGNORECASE)

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                self._token.sub(r"\1<token>", arg) if isinstance(arg, str) else arg
                for arg in record.args
            )
        record.msg = self._token.sub(r"\1<token>", str(record.msg))
        return True
