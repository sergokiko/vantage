from pathlib import Path
from typing import Protocol

from locator.domain.media.capture import CaptureMetadata


class MetadataReader(Protocol):
    """Reads EXIF/XMP and any embedded telemetry from a photo or video file."""

    def read(self, path: Path) -> CaptureMetadata: ...
