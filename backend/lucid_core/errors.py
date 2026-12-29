"""One error type for everything the user should read. `code` is stable; `message` is plain English."""

from __future__ import annotations

from typing import Any


class LucidError(Exception):
    def __init__(self, status: int, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra


def not_found(what: str) -> LucidError:
    return LucidError(404, "not_found", f"{what} not found.")
