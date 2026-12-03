"""How a running job learns it was cancelled: a token its stages check between steps."""

from __future__ import annotations

import threading

from locator.core.errors import AppError


class CancelledError(AppError):
    code = "cancelled"


class CancelToken:
    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise CancelledError("the job was cancelled")
