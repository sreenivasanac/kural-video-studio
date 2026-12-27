"""CLI helper for generating Argon2id password hashes for KURAL_ADMIN_PASSWORD_HASH."""

from __future__ import annotations

import argparse
import getpass
import sys

from kural_api.deps import hash_password


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="kural-hash-password",
        description="Generate an Argon2id password hash without passing secrets on the command line.",
    )
    parser.add_argument(
        "--stdin",
        action="store_true",
        help="Read password from stdin instead of prompting interactively.",
    )
    parser.add_argument(
        "--allow-short",
        action="store_true",
        help="Allow passwords shorter than 12 characters.",
    )
    args = parser.parse_args(argv)

    if args.stdin:
        raw = sys.stdin.readline().rstrip("\r\n")
    else:
        raw = getpass.getpass("Password: ")
        confirm = getpass.getpass("Confirm password: ")
        if raw != confirm:
            print("Error: passwords do not match.", file=sys.stderr)
            return 1

    if not raw:
        print("Error: password must not be empty.", file=sys.stderr)
        return 1
    if not args.allow_short and len(raw) < 12:
        print("Error: password must be at least 12 characters (use --allow-short to override).", file=sys.stderr)
        return 1

    print(hash_password(raw))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
