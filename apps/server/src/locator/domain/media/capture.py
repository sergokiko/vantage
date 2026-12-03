"""What a camera file tells us about where and how it was captured."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from locator.domain.camera.conventions import HeadingPitchRoll


class MediaKind(StrEnum):
    PHOTO = "photo"
    VIDEO = "video"


class AltitudeReference(StrEnum):
    """What a reported altitude is measured against."""

    ELLIPSOID = "ellipsoid"
    MEAN_SEA_LEVEL = "msl"
    TAKEOFF = "takeoff"


@dataclass(frozen=True, slots=True)
class ReportedAltitude:
    value_m: float
    reference: AltitudeReference
    source: str  # e.g. "XMP drone-dji:AbsoluteAltitude"


@dataclass(frozen=True, slots=True)
class TelemetrySample:
    """One timed position report from a flight log (SRT, embedded track)."""

    t: float  # seconds from the start of the video
    lat: float
    lon: float
    altitudes: tuple[ReportedAltitude, ...] = ()
    gimbal: HeadingPitchRoll | None = None
    focal_35mm: float | None = None


@dataclass(frozen=True, slots=True)
class CaptureMetadata:
    make: str | None = None
    model: str | None = None
    width: int | None = None
    height: int | None = None
    duration_s: float | None = None
    captured_at: datetime | None = None
    lat: float | None = None
    lon: float | None = None
    altitudes: tuple[ReportedAltitude, ...] = ()
    gimbal: HeadingPitchRoll | None = None
    flight_yaw: float | None = None
    focal_35mm: float | None = None
    focal_mm: float | None = None
    telemetry: tuple[TelemetrySample, ...] = field(default=())

    @property
    def has_position(self) -> bool:
        return self.lat is not None and self.lon is not None and not (self.lat == 0.0 and self.lon == 0.0)

    @property
    def has_track(self) -> bool:
        return len(self.telemetry) >= 2

    @property
    def is_drone(self) -> bool:
        brand = f"{self.make or ''} {self.model or ''}".lower()
        return any(k in brand for k in ("dji", "fc", "autel", "parrot", "skydio", "hasselblad"))

    def altitude(self, reference: AltitudeReference) -> ReportedAltitude | None:
        return next((a for a in self.altitudes if a.reference is reference), None)


_VIDEO_EXT = (".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".lrv")
_PHOTO_EXT = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".dng", ".webp", ".heic")
_SIDECAR_EXT = (".srt",)


def media_kind_for(filename: str, content_type: str = "") -> MediaKind | None:
    name = filename.lower()
    if content_type.startswith("video/") or name.endswith(_VIDEO_EXT):
        return MediaKind.VIDEO
    if content_type.startswith("image/") or name.endswith(_PHOTO_EXT):
        return MediaKind.PHOTO
    return None


def is_telemetry_sidecar(filename: str) -> bool:
    return filename.lower().endswith(_SIDECAR_EXT)
