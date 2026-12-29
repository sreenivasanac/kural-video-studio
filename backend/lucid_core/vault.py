"""AES-256-GCM encryption for provider keys, with versioned keys so they can be rotated."""

from __future__ import annotations

import base64
import binascii
import json
import os
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from lucid_core.config import Settings


class VaultError(RuntimeError):
    pass


@dataclass
class Sealed:
    key_version: str
    nonce: bytes
    ciphertext: bytes


def _decode_key(version: str, encoded: str) -> bytes:
    try:
        key = base64.b64decode(encoded, validate=True)
    except binascii.Error as error:
        raise VaultError(f"Vault key {version} is not valid base64.") from error
    if len(key) != 32:
        raise VaultError(f"Vault key {version} must be 32 bytes, base64-encoded.")
    return key


class Vault:
    def __init__(self, active_version: str, keys: dict[str, str]) -> None:
        self._keys = {version: _decode_key(version, value) for version, value in keys.items()}
        if active_version not in self._keys:
            raise VaultError("No vault key is configured. Set LUCID_VAULT_KEY.")
        self._active = active_version

    @classmethod
    def from_settings(cls, settings: Settings) -> Vault:
        keys = json.loads(settings.vault_keys_json) if settings.vault_keys_json else {}
        if settings.vault_key:
            keys[settings.vault_key_version] = settings.vault_key
        return cls(settings.vault_key_version, keys)

    def encrypt(self, plaintext: str, *, context: str) -> Sealed:
        """`context` (owner and provider) is authenticated, so a row can't be moved to another user."""
        nonce = os.urandom(12)
        cipher = AESGCM(self._keys[self._active])
        return Sealed(
            self._active, nonce, cipher.encrypt(nonce, plaintext.encode(), context.encode())
        )

    def decrypt(self, sealed: Sealed, *, context: str) -> str:
        key = self._keys.get(sealed.key_version)
        if key is None:
            raise VaultError(f"Vault key {sealed.key_version} is no longer configured.")
        try:
            return AESGCM(key).decrypt(sealed.nonce, sealed.ciphertext, context.encode()).decode()
        except InvalidTag as error:
            raise VaultError("This saved key could not be decrypted.") from error
