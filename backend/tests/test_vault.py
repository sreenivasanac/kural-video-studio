import base64
import json

import pytest

from lucid_core.vault import Vault, VaultError

K1, K2 = (base64.b64encode(bytes([n]) * 32).decode() for n in (1, 2))


def test_round_trip_hides_the_plaintext():
    vault = Vault("v1", {"v1": K1})
    sealed = vault.encrypt("sk-secret", context="user:gemini")
    assert b"sk-secret" not in sealed.ciphertext
    assert sealed.key_version == "v1"
    assert vault.decrypt(sealed, context="user:gemini") == "sk-secret"


def test_same_plaintext_never_encrypts_the_same_way_twice():
    vault = Vault("v1", {"v1": K1})
    a, b = (vault.encrypt("same", context="c") for _ in range(2))
    assert a.nonce != b.nonce and a.ciphertext != b.ciphertext


def test_rotation_reads_old_keys_and_writes_with_the_new_one():
    old = Vault("v1", {"v1": K1}).encrypt("secret", context="c")
    rotated = Vault("v2", {"v1": K1, "v2": K2})
    assert rotated.decrypt(old, context="c") == "secret"
    assert rotated.encrypt("secret", context="c").key_version == "v2"
    with pytest.raises(VaultError):
        Vault("v2", {"v2": K2}).decrypt(old, context="c")


@pytest.mark.parametrize("change", ["key", "context", "ciphertext"])
def test_tampering_is_rejected(change):
    sealed = Vault("v1", {"v1": K1}).encrypt("secret", context="user1:gemini")
    context, vault = "user1:gemini", Vault("v1", {"v1": K1})
    if change == "key":
        vault = Vault("v1", {"v1": K2})
    elif change == "context":
        context = "user2:gemini"  # a row copied to another account must not decrypt
    else:
        sealed.ciphertext = bytes([sealed.ciphertext[0] ^ 1]) + sealed.ciphertext[1:]
    with pytest.raises(VaultError):
        vault.decrypt(sealed, context=context)


def test_bad_or_missing_keys_are_refused():
    with pytest.raises(VaultError):
        Vault("v1", {"v1": base64.b64encode(b"short").decode()})
    with pytest.raises(VaultError):
        Vault("v1", {})


def test_from_settings_merges_retired_keys(settings):
    settings.vault_key, settings.vault_key_version = K2, "v2"
    settings.vault_keys_json = json.dumps({"v1": K1})
    old = Vault("v1", {"v1": K1}).encrypt("secret", context="c")
    assert Vault.from_settings(settings).decrypt(old, context="c") == "secret"
