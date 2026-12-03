from pathlib import Path
from typing import Protocol

from locator.domain.media.capture import TelemetrySample


class TelemetryReader(Protocol):
    """Reads a flight-log sidecar such as a DJI .SRT file."""

    def read(self, path: Path) -> tuple[TelemetrySample, ...]: ...
