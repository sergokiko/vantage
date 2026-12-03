"""Base error with a stable, machine-readable code.

Feature errors subclass this; the HTTP edge maps them to ``{"code": ...}`` and a
status, so no layer below transport knows about HTTP.
"""

from __future__ import annotations


class AppError(Exception):
    code: str = "app_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code


class NotFoundError(AppError):
    code = "not_found"


class ConflictError(AppError):
    code = "conflict"


class InvalidInputError(AppError):
    code = "invalid_input"
