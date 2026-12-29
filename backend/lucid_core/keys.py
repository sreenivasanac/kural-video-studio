"""Provider keys: the user's saved (encrypted) key first, then the server's environment."""

from __future__ import annotations

from sqlalchemy import select

from lucid_core.config import get_settings
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError
from lucid_core.http import NAMES
from lucid_core.models import ProviderCredential
from lucid_core.vault import Sealed, Vault, VaultError


def _context(user_id: str, provider: str) -> str:
    return f"{user_id}:{provider}"


def save_key(user_id: str, provider: str, key: str) -> str:
    """Encrypt and store a key. Returns the hint shown in Settings."""
    try:
        sealed = Vault.from_settings(get_settings()).encrypt(
            key, context=_context(user_id, provider)
        )
    except VaultError as error:
        raise LucidError(503, "vault_missing", f"Keys can't be saved yet: {error}") from error
    hint = "…" + key[-4:] if len(key) >= 12 else "saved"
    with write_session() as session:
        row = session.scalar(
            select(ProviderCredential).where(
                ProviderCredential.user_id == user_id, ProviderCredential.provider == provider
            )
        )
        if row is None:
            row = ProviderCredential(user_id=user_id, provider=provider)
            session.add(row)
        row.key_version, row.nonce, row.ciphertext = (
            sealed.key_version,
            sealed.nonce,
            sealed.ciphertext,
        )
        row.key_hint = hint
    return hint


def find_key(user_id: str, provider: str) -> str | None:
    settings = get_settings()
    with read_session() as session:
        row = session.scalar(
            select(ProviderCredential).where(
                ProviderCredential.user_id == user_id, ProviderCredential.provider == provider
            )
        )
    if row is None:
        return settings.provider_keys.get(provider) or None
    sealed = Sealed(row.key_version, row.nonce, row.ciphertext)
    try:
        return Vault.from_settings(settings).decrypt(sealed, context=_context(user_id, provider))
    except VaultError as error:
        raise LucidError(
            424,
            "key_unreadable",
            f"Your saved {NAMES.get(provider, provider)} key can't be read. Add it again.",
            provider=provider,
        ) from error


def require_key(user_id: str, provider: str) -> str:
    key = find_key(user_id, provider)
    if not key:
        name = NAMES.get(provider, provider)
        raise LucidError(
            424, "missing_key", f"Add your {name} key in Settings to use this.", provider=provider
        )
    return key


def available_providers(user_id: str) -> set[str]:
    with read_session() as session:
        saved = session.scalars(
            select(ProviderCredential.provider).where(ProviderCredential.user_id == user_id)
        ).all()
    return set(saved) | {p for p, key in get_settings().provider_keys.items() if key}
