"""Small runtime contracts shared by every layer: time, ids, progress, cancellation."""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime
from typing import Any, Protocol

from locator.core.errors import AppError


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


class Progress(Protocol):
    """Reports what a long-running step is doing; `evidence` is shown in the UI timeline."""

    def __call__(
        self, message: str, *, fraction: float | None = None, evidence: dict[str, Any] | None = None
    ) -> None: ...


class NullProgress:
    def __call__(
        self,
        message: str,  # noqa: ARG002
        *,
        fraction: float | None = None,  # noqa: ARG002
        evidence: dict[str, Any] | None = None,  # noqa: ARG002
    ) -> None:
        return None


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
