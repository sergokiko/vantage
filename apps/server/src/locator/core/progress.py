"""How a long step says what it is doing: a message, how far along it is, and evidence for the timeline."""

from __future__ import annotations

from typing import Any, Protocol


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
