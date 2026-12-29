"""`uv run lucid-hash-password`: make the value for LUCID_ADMIN_PASSWORD_HASH."""

from __future__ import annotations

import sys
from getpass import getpass

from lucid_api.security import MIN_PASSWORD_LENGTH, hash_password


def main() -> None:
    password = getpass(f"New password ({MIN_PASSWORD_LENGTH}+ characters): ")
    if len(password) < MIN_PASSWORD_LENGTH:
        sys.exit(f"Use at least {MIN_PASSWORD_LENGTH} characters.")
    if getpass("Repeat it: ") != password:
        sys.exit("The two passwords differ.")
    print(f"LUCID_ADMIN_PASSWORD_HASH='{hash_password(password)}'")
