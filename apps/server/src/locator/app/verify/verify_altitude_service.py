"""The last step of the cascade: altitudes decided against the 3D ground.

A drone reports its height three ways (see altitude.py): above sea level (often tens of metres
off), above the take-off point (usually good to a few metres) and rarely on the ellipsoid. Once
the 3D mesh says how high the ground is, the take-off-relative height can be trusted instead.
This service is the one place that does it: for a photo's GPS pose (before it is refined
visually, and when it is verified) and for a flight track. It also reports how high above the
3D ground every pose ends up.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable
from dataclasses import dataclass, replace

import numpy as np

from locator.app.fine.port.reference_scene import ReferenceScene
from locator.app.fine.terrain import terrain_height
from locator.app.metadata.altitude import resolve_altitude
from locator.app.metadata.port.geoid import GeoidModel
from locator.core.errors import AppError
from locator.core.progress import Progress
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import Geodetic, haversine_m
from locator.domain.localization.result import AltitudeReport, FlightTrack, PoseEstimate, Provenance
from locator.domain.media.capture import AltitudeReference, CaptureMetadata, ReportedAltitude, TelemetrySample

TAKEOFF_REL_ALT_M = 3.0  # a flight log whose first sample is this low started on the ground
MAX_GROUND_PROBES = 240  # ground-height probes along a flight track
BELOW_SURFACE_M = 2.0
DISAGREEMENT_WARN_M = 25.0


@dataclass(frozen=True, slots=True)
class Checked[T]:
    value: T
    attributions: tuple[str, ...] = ()  # of the 3D tiles the ground came from
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class _Ground:
    heights: list[float | None]
    attributions: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


class VerifyAltitudeService:
    def __init__(self, scene: ReferenceScene | None, geoid: GeoidModel) -> None:
        self._scene = scene  # None: no 3D ground to check against; the file's altitudes stand
        self._geoid = geoid

    # ------------------------------------------------------------------ photo
    def starting_pose(self, pose: CameraPose, meta: CaptureMetadata, progress: Progress) -> Checked[CameraPose]:
        """A GPS pose at the altitude the open ground near it supports, to refine visually from."""
        g = pose.geodetic
        ground = self._ground([g], progress, terrain=True)
        resolved = resolve_altitude(meta.altitudes, g.lat, g.lon, self._geoid, ground_ellipsoid_m=ground.heights[0])
        if resolved is not None and abs(resolved.report.ellipsoid_m - g.height) > 0.5:
            pose = _at_height(pose, resolved.report.ellipsoid_m)
        return Checked(pose, ground.attributions, ground.warnings)

    def photo(self, estimate: PoseEstimate, meta: CaptureMetadata | None, progress: Progress) -> Checked[PoseEstimate]:
        g = estimate.pose.geodetic
        probed = self._ground([g], progress, terrain=True)
        ground = probed.heights[0]
        warnings = list(probed.warnings)
        if estimate.provenance is Provenance.GPS_METADATA and meta is not None:
            # Now that the 3D ground is known, the altitude can be re-decided (see altitude.py).
            resolved = resolve_altitude(meta.altitudes, g.lat, g.lon, self._geoid, ground_ellipsoid_m=ground)
            if resolved is not None:
                warnings += resolved.warnings
                if abs(resolved.report.ellipsoid_m - g.height) > 0.5:
                    estimate = replace(estimate, pose=_at_height(estimate.pose, resolved.report.ellipsoid_m))
                    g = estimate.pose.geodetic
            elif ground is None and _only_relative(meta.altitudes):
                warnings.append(
                    "the file has only a height above the take-off point and the 3D ground could not be "
                    "checked; the altitude assumes a take-off at sea level"
                )
        msl = g.height - self._geoid.undulation(g.lat, g.lon)
        report = AltitudeReport(ellipsoid_m=g.height, msl_m=msl, ground_ellipsoid_m=ground)
        if report.agl_m is not None and report.agl_m < -BELOW_SURFACE_M:
            warnings.append(
                f"the camera ends up {-report.agl_m:.0f} m below the 3D surface; its altitude is likely wrong"
            )
        progress(
            "altitude checked against the 3D ground",
            evidence={
                "ellipsoid_m": round(g.height, 1),
                "msl_m": round(msl, 1),
                "agl_m": None if report.agl_m is None else round(report.agl_m, 1),
            },
        )
        return Checked(replace(estimate, altitude=report), probed.attributions, tuple(dict.fromkeys(warnings)))

    # ------------------------------------------------------------------ track
    def track(self, track: FlightTrack, meta: CaptureMetadata | None, progress: Progress) -> Checked[FlightTrack]:
        warnings: list[str] = []
        found: list[str] = []
        # Ground under (a subsample of) each take's path, for the take-off height and per-sample AGL.
        # Takes of an edited video can be kilometres apart, so each gets its own 3D area.
        grounds: list[float | None] = []
        for segment in track.segments():
            step = max(1, len(segment) // MAX_GROUND_PROBES)
            probe_idx = list(range(0, len(segment), step))
            probed = self._ground([segment[i].pose.geodetic for i in probe_idx], progress)
            grounds += [
                probed.heights[min(range(len(probe_idx)), key=lambda k: abs(probe_idx[k] - i))]
                for i in range(len(segment))
            ]
            found += probed.attributions
            warnings += probed.warnings

        log = meta.telemetry if meta is not None else ()
        takeoff = self._takeoff_ground(track, log, grounds, progress, warnings, found)
        by_time = {round(s.t, 3): s for s in log}
        rebuilt: list[PoseEstimate] = []
        moved: list[float] = []
        for est, ground in zip(track.samples, grounds, strict=True):
            pose = est.pose
            sample = by_time.get(round(est.t or 0.0, 3))
            if takeoff is not None and sample is not None:
                resolved = resolve_altitude(
                    sample.altitudes, sample.lat, sample.lon, self._geoid, takeoff_ground_ellipsoid_m=takeoff
                )
                if resolved is not None:
                    moved.append(resolved.report.ellipsoid_m - pose.geodetic.height)
                    pose = _at_height(pose, resolved.report.ellipsoid_m)
            g = pose.geodetic
            report = AltitudeReport(g.height, g.height - self._geoid.undulation(g.lat, g.lon), ground)
            rebuilt.append(replace(est, pose=pose, altitude=report))

        if moved and not _only_relative(a for s in log for a in s.altitudes):
            gap = statistics.median(abs(m) for m in moved)
            if gap > DISAGREEMENT_WARN_M:
                warnings.append(
                    f"the flight log's absolute altitudes are about {gap:.0f} m off its take-off-relative ones; "
                    "the relative ones are used"
                )
        below = sum(
            1 for e in rebuilt if e.altitude is not None and e.altitude.agl_m is not None and e.altitude.agl_m < -2
        )
        if below:
            warnings.append(
                f"{below} track positions end up below the 3D surface; the altitude source is likely biased"
            )
        return Checked(
            FlightTrack(tuple(rebuilt), track.breaks), tuple(dict.fromkeys(found)), tuple(dict.fromkeys(warnings))
        )

    def _takeoff_ground(
        self,
        track: FlightTrack,
        log: tuple[TelemetrySample, ...],
        grounds: list[float | None],
        progress: Progress,
        warnings: list[str],
        found: list[str],
    ) -> float | None:
        """The 3D ground the take-off-relative heights start from, or None when the absolute ones stand.

        Decided from the whole flight log, not the chosen part: a part that starts in the air must
        get the same heights as the whole video does.
        """
        if not log or not track.samples or track.samples[0].provenance is not Provenance.TELEMETRY:
            return None
        first = log[0]
        rel0 = next((a.value_m for a in first.altitudes if a.reference is AltitudeReference.TAKEOFF), None)
        only_relative = _only_relative(a for s in log for a in s.altitudes)
        if rel0 is None or (rel0 >= TAKEOFF_REL_ALT_M and not only_relative):
            return None  # filmed from the air with an absolute altitude: where it took off is not known
        if abs((track.samples[0].t or 0.0) - first.t) < 1e-3:
            ground = grounds[0] if grounds else None
        else:  # the chosen part starts later: the take-off point lies outside it
            probed = self._ground([Geodetic(first.lat, first.lon)], progress)
            ground = probed.heights[0]
            found += probed.attributions
            warnings += probed.warnings
        if ground is None:
            if only_relative:
                warnings.append(
                    "the flight log has only heights above the take-off point and the 3D ground could not be "
                    "checked; heights assume a take-off at sea level"
                )
            return None
        warnings.append("altitudes use the drone's take-off-relative height on top of the 3D ground at take-off")
        if rel0 >= TAKEOFF_REL_ALT_M:
            warnings.append(
                "the flight log has only heights above the take-off point and starts in the air; assumed the "
                "drone took off at the height of the ground below its first logged position"
            )
        return ground

    # ------------------------------------------------------------------ ground
    def _ground(self, points: list[Geodetic], progress: Progress, *, terrain: bool = False) -> _Ground:
        """Mesh surface height below each point, or with ``terrain`` the open ground near it (not a roof)."""
        if self._scene is None or not points:
            return _Ground([None] * len(points))
        centre = Geodetic(float(np.mean([p.lat for p in points])), float(np.mean([p.lon for p in points])))
        radius = max(250.0, max(haversine_m(centre, p) for p in points) + 250.0)
        try:
            view = self._scene.open(centre, radius, progress)
        except AppError as exc:
            return _Ground(
                [None] * len(points), warnings=(f"could not load the 3D ground for an altitude check ({exc.message})",)
            )
        try:
            if terrain:
                return _Ground([terrain_height(view, p.lat, p.lon) for p in points], view.attributions)
            return _Ground([view.ground_height(p.lat, p.lon) for p in points], view.attributions)
        finally:
            view.close()


def _at_height(pose: CameraPose, ellipsoid_m: float) -> CameraPose:
    g = pose.geodetic
    return CameraPose(Geodetic(g.lat, g.lon, ellipsoid_m).to_ecef(), pose.rotation_ecef)


def _only_relative(altitudes: Iterable[ReportedAltitude]) -> bool:
    """Heights above the take-off point and nothing absolute (older DJI flight logs)."""
    return {a.reference for a in altitudes} == {AltitudeReference.TAKEOFF}
