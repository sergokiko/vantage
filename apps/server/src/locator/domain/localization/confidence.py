"""Turns match evidence into a confidence level and an honest label."""

from __future__ import annotations

from dataclasses import dataclass

from locator.domain.localization.result import Confidence, ConfidenceLevel, PoseQuality, Provenance

_LEVEL_ORDER = {ConfidenceLevel.LOW: 0, ConfidenceLevel.MEDIUM: 1, ConfidenceLevel.HIGH: 2}


@dataclass(frozen=True, slots=True)
class MatchThresholds:
    min_inliers: int
    max_reprojection_px: float
    min_coverage: float

    def met_by(self, q: PoseQuality) -> bool:
        return (
            q.inliers >= self.min_inliers
            and q.median_reprojection_px <= self.max_reprojection_px
            and q.coverage >= self.min_coverage
        )


@dataclass(frozen=True, slots=True)
class ConfidencePolicy:
    """Thresholds assume reprojection errors measured on a ~1024 px wide image."""

    auto_high: MatchThresholds = MatchThresholds(60, 2.0, 0.25)
    auto_medium: MatchThresholds = MatchThresholds(25, 4.0, 0.10)
    manual_high: MatchThresholds = MatchThresholds(6, 3.0, 0.20)
    manual_medium: MatchThresholds = MatchThresholds(4, 8.0, 0.05)

    def assess(
        self, provenance: Provenance, quality: PoseQuality | None = None, *, has_orientation: bool = True
    ) -> Confidence:
        if provenance in (Provenance.GPS_METADATA, Provenance.TELEMETRY):
            return self._metadata(provenance, has_orientation)
        if quality is None:
            return Confidence(ConfidenceLevel.LOW, provenance.value.replace("_", " "), ("no match evidence",))
        if provenance is Provenance.USER_ASSISTED:
            level = self._level(quality, self.manual_high, self.manual_medium)
            label = f"user-assisted ({quality.inliers} points, {quality.median_reprojection_px:.1f} px)"
        else:
            level = self._level(quality, self.auto_high, self.auto_medium)
            prefix = (
                "GPS + visual refinement"
                if provenance is Provenance.GPS_VISUAL_REFINED
                else provenance.value.replace("_", "-")
            )
            label = f"{prefix} ({quality.inliers} inliers, {quality.median_reprojection_px:.1f} px)"
        if quality.uncertainty_m is not None:
            label += f", ±{quality.uncertainty_m:.0f} m"
        return Confidence(level, label, self._reasons(quality, provenance))

    def is_acceptable(self, provenance: Provenance, quality: PoseQuality) -> bool:
        """Whether an automatic result may be shown without asking the user."""
        return at_least(self.assess(provenance, quality).level, ConfidenceLevel.MEDIUM)

    @staticmethod
    def _level(q: PoseQuality, high: MatchThresholds, medium: MatchThresholds) -> ConfidenceLevel:
        if high.met_by(q):
            return ConfidenceLevel.HIGH
        if medium.met_by(q):
            return ConfidenceLevel.MEDIUM
        return ConfidenceLevel.LOW

    @staticmethod
    def _metadata(provenance: Provenance, has_orientation: bool) -> Confidence:
        label = "from GPS metadata" if provenance is Provenance.GPS_METADATA else "from flight telemetry"
        if not has_orientation:
            return Confidence(
                ConfidenceLevel.MEDIUM,
                f"{label} (position only)",
                ("no gimbal angles in the file; viewing direction is a guess",),
            )
        return Confidence(
            ConfidenceLevel.HIGH,
            label,
            ("consumer GNSS is typically ±2-5 m horizontally; barometric altitude can be off by tens of metres",),
        )

    def _reasons(self, q: PoseQuality, provenance: Provenance) -> tuple[str, ...]:
        medium = self.manual_medium if provenance is Provenance.USER_ASSISTED else self.auto_medium
        reasons: list[str] = []
        if q.inliers < medium.min_inliers:
            reasons.append(f"only {q.inliers} consistent matches")
        if q.median_reprojection_px > medium.max_reprojection_px:
            reasons.append(f"high reprojection error ({q.median_reprojection_px:.1f} px)")
        if q.coverage < medium.min_coverage:
            reasons.append("matches cluster in a small part of the image")
        return tuple(reasons)


def at_least(level: ConfidenceLevel, minimum: ConfidenceLevel) -> bool:
    return _LEVEL_ORDER[level] >= _LEVEL_ORDER[minimum]
