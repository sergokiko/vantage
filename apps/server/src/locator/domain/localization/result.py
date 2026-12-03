"""What a localization produces: a pose (photo) or a timed track (video)."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from enum import StrEnum

from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import Geodetic


class Provenance(StrEnum):
    GPS_METADATA = "gps_metadata"
    GPS_VISUAL_REFINED = "gps_visual_refined"
    TELEMETRY = "telemetry"
    AUTO_MATCHED = "auto_matched"
    USER_ASSISTED = "user_assisted"
    TRACKED = "tracked"
    INTERPOLATED = "interpolated"


class ConfidenceLevel(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


@dataclass(frozen=True, slots=True)
class PoseQuality:
    """Evidence from image-to-3D matching. Absent for metadata-only poses."""

    inliers: int
    median_reprojection_px: float
    coverage: float  # fraction of the image area spanned by inliers (convex hull)
    uncertainty_m: float | None = None


@dataclass(frozen=True, slots=True)
class Confidence:
    level: ConfidenceLevel
    label: str  # human-readable, e.g. "auto-matched (214 inliers, 1.3 px)"
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AltitudeReport:
    ellipsoid_m: float
    msl_m: float | None
    ground_ellipsoid_m: float | None  # height of the 3D mesh under the camera

    @property
    def agl_m(self) -> float | None:
        return None if self.ground_ellipsoid_m is None else self.ellipsoid_m - self.ground_ellipsoid_m


@dataclass(frozen=True, slots=True)
class PoseEstimate:
    pose: CameraPose
    intrinsics: Intrinsics
    provenance: Provenance
    confidence: Confidence
    altitude: AltitudeReport | None = None
    quality: PoseQuality | None = None
    look_at: Geodetic | None = None  # where the optical axis meets the mesh
    t: float | None = None  # video time, seconds


@dataclass(frozen=True, slots=True)
class FlightTrack:
    """Time-ordered camera poses. An edited video is several takes filmed in different places:
    ``breaks`` lists the sample indices where a new take starts, so nothing is interpolated
    (or drawn) between the end of one take and the start of the next."""

    samples: tuple[PoseEstimate, ...]
    breaks: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        times = [s.t for s in self.samples]
        if any(t is None for t in times):
            raise ValueError("track samples need timestamps")
        if any(b < a for a, b in itertools.pairwise(times)):  # type: ignore[operator]
            raise ValueError("track samples must be time-ordered")
        if any(not 0 < i < len(self.samples) for i in self.breaks) or list(self.breaks) != sorted(set(self.breaks)):
            raise ValueError("track breaks must be increasing sample indices inside the track")

    @staticmethod
    def from_segments(segments: list[list[PoseEstimate]]) -> FlightTrack:
        """Joins takes (each time-ordered, not overlapping) into one track."""
        ordered = sorted((s for s in segments if s), key=lambda s: s[0].t or 0.0)
        samples: list[PoseEstimate] = []
        breaks: list[int] = []
        for segment in ordered:
            if samples:
                breaks.append(len(samples))
            samples.extend(segment)
        return FlightTrack(tuple(samples), tuple(breaks))

    def within(self, start_s: float, end_s: float | None) -> FlightTrack | None:
        """The part of the track between two times (None: to its end), or None if under two samples remain."""
        keep = [
            i
            for i, s in enumerate(self.samples)
            if (s.t or 0.0) >= start_s - 1e-6 and (end_s is None or (s.t or 0.0) <= end_s + 1e-6)
        ]
        if len(keep) < 2:
            return None
        first, last = keep[0], keep[-1]  # time-ordered samples: the kept ones are contiguous
        return FlightTrack(self.samples[first : last + 1], tuple(b - first for b in self.breaks if first < b <= last))

    def segments(self) -> list[tuple[PoseEstimate, ...]]:
        edges = [0, *self.breaks, len(self.samples)]
        return [self.samples[a:b] for a, b in itertools.pairwise(edges) if b > a]

    @property
    def duration_s(self) -> float:
        """Time covered by located takes (gaps between takes are not counted)."""
        return sum(float(s[-1].t or 0.0) - float(s[0].t or 0.0) for s in self.segments())

    def length_m(self) -> float:
        return sum(a.pose.distance_to(b.pose) for segment in self.segments() for a, b in itertools.pairwise(segment))


@dataclass(frozen=True, slots=True)
class LocalizationResult:
    photo: PoseEstimate | None = None
    track: FlightTrack | None = None
    warnings: tuple[str, ...] = ()
    attributions: tuple[str, ...] = field(default=())

    def __post_init__(self) -> None:
        if (self.photo is None) == (self.track is None):
            raise ValueError("a result is either a photo pose or a flight track")
