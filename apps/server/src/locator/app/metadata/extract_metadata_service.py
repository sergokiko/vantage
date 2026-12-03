"""Step 1 of the cascade: read whatever position data the file carries."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from locator.app.metadata.altitude import relative_only, resolve_altitude
from locator.app.metadata.port.geoid import GeoidModel
from locator.app.metadata.port.metadata_reader import MetadataReader
from locator.app.metadata.port.telemetry_reader import TelemetryReader
from locator.core.progress import NullProgress, Progress
from locator.domain.camera.conventions import HeadingPitchRoll
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.lens_priors import intrinsics_from_tags
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import EnuFrame, Geodetic
from locator.domain.localization.confidence import ConfidencePolicy
from locator.domain.localization.region import Region, RegionSource
from locator.domain.localization.result import FlightTrack, PoseEstimate, Provenance
from locator.domain.media.capture import CaptureMetadata, MediaKind, TelemetrySample

# Without gimbal angles, show the camera looking forward and moderately down.
ASSUMED_PITCH_DEG = -30.0
MIN_MOTION_FOR_HEADING_M = 1.5
# On consumer DJI drones (camera models "FC...") the camera cannot turn sideways relative to the
# airframe beyond a few degrees, so a gimbal yaw tag far from the compass heading is a bad tag.
# Seen on real photos: Mini 3 Pro files with the gimbal yaw ~180 degrees off, Mini 4 Pro / Mini SE /
# Air 2S files 30-120 degrees off; rendering the 3D tiles at both headings showed the compass right.
MAX_GIMBAL_FLIGHT_YAW_GAP_DEG = 20.0
# A GPS tag that gives no pose (a video's, or a photo's without any altitude) still says where the
# camera stood; what it filmed is usually within a few hundred metres.
GPS_REGION_M = 400.0


@dataclass(frozen=True, slots=True)
class MetadataOutcome:
    metadata: CaptureMetadata
    photo: PoseEstimate | None = None
    track: FlightTrack | None = None
    region: Region | None = None  # where a GPS tag that gives no pose puts the camera
    intrinsics_source: str = ""
    warnings: tuple[str, ...] = ()


class ExtractMetadataService:
    def __init__(
        self,
        reader: MetadataReader,
        telemetry_reader: TelemetryReader,
        geoid: GeoidModel,
        confidence: ConfidencePolicy,
    ) -> None:
        self._reader = reader
        self._telemetry_reader = telemetry_reader
        self._geoid = geoid
        self._confidence = confidence

    def execute(
        self,
        media_path: Path,
        kind: MediaKind,
        sidecars: Sequence[Path] = (),
        progress: Progress | None = None,
    ) -> MetadataOutcome:
        report = progress or NullProgress()
        metadata = self._reader.read(media_path)
        for sidecar in sidecars:
            samples = self._telemetry_reader.read(sidecar)
            if samples:
                report(f"read {len(samples)} telemetry samples from {sidecar.name}", evidence={"samples": len(samples)})
                metadata = _with_telemetry(metadata, samples)
                break

        width, height = metadata.width or 0, metadata.height or 0
        if width <= 0 or height <= 0:
            return MetadataOutcome(metadata, warnings=("could not read the image size",))
        intrinsics, k_source = intrinsics_from_tags(
            width, height, focal_35mm=metadata.focal_35mm, model=metadata.model, video=kind is MediaKind.VIDEO
        )

        warnings: tuple[str, ...] = ()
        if kind is MediaKind.VIDEO and metadata.has_track:
            track, warnings = self._track(metadata, intrinsics)
            if track is not None:
                report(
                    f"flight track with {len(track.samples)} samples from telemetry",
                    evidence={"samples": len(track.samples), "length_m": round(track.length_m(), 1)},
                )
                return MetadataOutcome(metadata, track=track, intrinsics_source=k_source, warnings=warnings)

        # A video's own GPS tag is one point, not a flight: it narrows the search, the frames do the rest.
        if kind is MediaKind.PHOTO and metadata.has_position:
            photo, photo_warnings = self._photo(metadata, intrinsics)
            if photo is not None:
                g = photo.pose.geodetic
                report(
                    "camera position found in the file's GPS metadata",
                    evidence={"lat": round(g.lat, 7), "lon": round(g.lon, 7), "gimbal": metadata.gimbal is not None},
                )
                return MetadataOutcome(metadata, photo=photo, intrinsics_source=k_source, warnings=photo_warnings)
            warnings += photo_warnings

        if metadata.has_position:
            assert metadata.lat is not None
            assert metadata.lon is not None
            source = "video" if kind is MediaKind.VIDEO else "photo"
            region = Region(
                Geodetic(metadata.lat, metadata.lon), GPS_REGION_M, f"the {source}'s GPS tag", RegionSource.METADATA
            )
            report(
                f"the {source}'s GPS tag says where the camera was; locating it from the "
                + ("frames" if kind is MediaKind.VIDEO else "picture"),
                evidence={"lat": round(metadata.lat, 7), "lon": round(metadata.lon, 7)},
            )
            return MetadataOutcome(metadata, region=region, intrinsics_source=k_source, warnings=warnings)

        report("no usable GPS metadata in the file", evidence={"make": metadata.make, "model": metadata.model})
        return MetadataOutcome(metadata, intrinsics_source=k_source, warnings=warnings)

    # ------------------------------------------------------------------
    def _photo(self, metadata: CaptureMetadata, intrinsics: Intrinsics) -> tuple[PoseEstimate | None, tuple[str, ...]]:
        assert metadata.lat is not None
        assert metadata.lon is not None
        resolved = resolve_altitude(metadata.altitudes, metadata.lat, metadata.lon, self._geoid) or relative_only(
            metadata.altitudes, metadata.lat, metadata.lon, self._geoid
        )
        if resolved is None:
            return None, ("the GPS position has no altitude; the camera is located from the picture around it",)
        hpr, heading_warning = camera_orientation(metadata)
        position = Geodetic(metadata.lat, metadata.lon, resolved.report.ellipsoid_m)
        confidence = self._confidence.assess(Provenance.GPS_METADATA, has_orientation=metadata.gimbal is not None)
        estimate = PoseEstimate(
            pose=CameraPose.from_geodetic_hpr(position, hpr),
            intrinsics=intrinsics,
            provenance=Provenance.GPS_METADATA,
            confidence=confidence,
            altitude=resolved.report,
        )
        return estimate, (*resolved.warnings, *([heading_warning] if heading_warning else []))

    def _track(self, metadata: CaptureMetadata, intrinsics: Intrinsics) -> tuple[FlightTrack | None, tuple[str, ...]]:
        """The flight log as a track; None if fewer than two of its positions have an altitude.

        Older DJI logs (Phantom 4, Mavic Pro / 2) give only the height above the take-off point:
        such samples are kept at a placeholder height that the verify step replaces with the 3D
        ground at take-off plus that height.
        """
        samples = metadata.telemetry
        origin = Geodetic(samples[0].lat, samples[0].lon, 0.0)
        frame = EnuFrame(origin)
        warnings: set[str] = set()
        estimates: list[PoseEstimate] = []
        headings = _motion_headings(samples, frame)
        has_gimbal = all(s.gimbal is not None for s in samples)
        confidence = self._confidence.assess(Provenance.TELEMETRY, has_orientation=has_gimbal)
        for sample, heading in zip(samples, headings, strict=True):
            resolved = resolve_altitude(sample.altitudes, sample.lat, sample.lon, self._geoid) or relative_only(
                sample.altitudes, sample.lat, sample.lon, self._geoid
            )
            if resolved is None:
                warnings.add("some telemetry samples have no altitude and were skipped")
                continue
            warnings.update(resolved.warnings)
            hpr = sample.gimbal or HeadingPitchRoll(heading, ASSUMED_PITCH_DEG)
            position = Geodetic(sample.lat, sample.lon, resolved.report.ellipsoid_m)
            estimates.append(
                PoseEstimate(
                    CameraPose.from_geodetic_hpr(position, hpr),
                    intrinsics,
                    Provenance.TELEMETRY,
                    confidence,
                    altitude=resolved.report,
                    t=sample.t,
                )
            )
        if len(estimates) < 2:
            return None, ("the flight log has fewer than two positions with an altitude; locating the video visually",)
        if not has_gimbal:
            warnings.add("telemetry has no gimbal angles; the view direction follows the flight direction")
        return FlightTrack(tuple(estimates)), tuple(sorted(warnings))


def _with_telemetry(metadata: CaptureMetadata, samples: tuple[TelemetrySample, ...]) -> CaptureMetadata:
    focal = metadata.focal_35mm or next((s.focal_35mm for s in samples if s.focal_35mm), None)
    return replace(metadata, telemetry=samples, focal_35mm=focal)


def camera_orientation(metadata: CaptureMetadata) -> tuple[HeadingPitchRoll, str | None]:
    """The camera's heading/pitch/roll from a photo's tags, and a warning if a tag was overruled."""
    gimbal, flight_yaw = metadata.gimbal, metadata.flight_yaw
    if gimbal is None:
        return HeadingPitchRoll(flight_yaw or 0.0, ASSUMED_PITCH_DEG), None
    if flight_yaw is None or not (metadata.model or "").upper().startswith("FC"):
        return gimbal, None
    gap = abs((gimbal.heading - flight_yaw + 540.0) % 360.0 - 180.0)
    if gap <= MAX_GIMBAL_FLIGHT_YAW_GAP_DEG:
        return gimbal, None
    return HeadingPitchRoll(flight_yaw % 360.0, gimbal.pitch, gimbal.roll), (
        f"the gimbal's yaw tag ({gimbal.heading:.0f} degrees) is {gap:.0f} degrees off the drone's compass heading "
        f"({flight_yaw % 360.0:.0f} degrees); this camera cannot turn that far, so the compass heading is used"
    )


def _motion_headings(samples: Sequence[TelemetrySample], frame: EnuFrame) -> list[float]:
    """Heading of travel at each sample, holding the last good value while hovering."""
    pts = [frame.geodetic_to_local(Geodetic(s.lat, s.lon, 0.0)) for s in samples]
    raw: list[float | None] = []
    for i in range(len(pts)):
        d = pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]
        moving = math.hypot(d[0], d[1]) >= MIN_MOTION_FOR_HEADING_M
        raw.append(math.degrees(math.atan2(d[0], d[1])) % 360.0 if moving else None)
    first = next((h for h in raw if h is not None), 0.0)
    headings: list[float] = []
    last = first
    for h in raw:
        last = h if h is not None else last
        headings.append(last)
    return headings
