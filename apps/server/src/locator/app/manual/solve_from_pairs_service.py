"""The user-assisted fallback: a pose from a handful of clicked point pairs.

With six or more pairs the focal length is estimated too; with four or five it is
taken from the file's metadata or a typical lens. Pairs should be spread across the
image and at different heights (rooftops and street level) to pin down the pose.
When the pairs disagree, the error names the one that does not fit, if one alone is to blame.
"""

from __future__ import annotations

import numpy as np

from locator.app.fine.pose_solver import PnpSolution, solve_pnp
from locator.core.errors import InvalidInputError
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.geo.frames import EnuFrame, Geodetic
from locator.domain.job.input_request import PointPair
from locator.domain.localization.confidence import ConfidencePolicy
from locator.domain.localization.result import AltitudeReport, PoseEstimate, Provenance

MIN_PAIRS = 4
FOCAL_FREE_PAIRS = 6


class PairsInconsistentError(InvalidInputError):
    code = "pairs_inconsistent"


class SolveFromPairsService:
    def __init__(self, confidence: ConfidencePolicy) -> None:
        self._confidence = confidence

    def execute(self, pairs: tuple[PointPair, ...], intrinsics_prior: Intrinsics, *, focal_known: bool) -> PoseEstimate:
        if len(pairs) < MIN_PAIRS:
            raise InvalidInputError(f"at least {MIN_PAIRS} point pairs are needed, got {len(pairs)}")
        solution = _solve(pairs, intrinsics_prior, focal_known)
        if solution is None:
            raise PairsInconsistentError(_why_inconsistent(pairs, intrinsics_prior, focal_known))
        quality = solution.quality(np.array([p.pixel for p in pairs], dtype=np.float64))
        g = solution.pose.geodetic
        return PoseEstimate(
            pose=solution.pose,
            intrinsics=solution.intrinsics,
            provenance=Provenance.USER_ASSISTED,
            confidence=self._confidence.assess(Provenance.USER_ASSISTED, quality),
            altitude=AltitudeReport(ellipsoid_m=g.height, msl_m=None, ground_ellipsoid_m=None),
            quality=quality,
        )


def _solve(pairs: tuple[PointPair, ...], intrinsics_prior: Intrinsics, focal_known: bool) -> PnpSolution | None:
    px = np.array([p.pixel for p in pairs], dtype=np.float64)
    world = np.array([p.world.to_ecef() for p in pairs])
    centre = Geodetic.from_ecef(world.mean(axis=0))
    frame = EnuFrame(centre.with_height(0.0))
    estimate_focal = not focal_known and len(pairs) >= FOCAL_FREE_PAIRS
    # Clicks are imprecise; tolerate a few percent of the image width.
    threshold = max(8.0, 0.012 * intrinsics_prior.width)
    solution = solve_pnp(
        px, world, intrinsics_prior, frame, focal_known=not estimate_focal, threshold_px=threshold, min_points=MIN_PAIRS
    )
    return solution if solution is not None and solution.inlier_count >= MIN_PAIRS else None


def _why_inconsistent(pairs: tuple[PointPair, ...], intrinsics_prior: Intrinsics, focal_known: bool) -> str:
    """Which pair to fix: the one whose removal leaves pairs that agree, when exactly one does."""
    if len(pairs) > MIN_PAIRS:
        fits_without = [
            i for i in range(len(pairs)) if _solve(pairs[:i] + pairs[i + 1 :], intrinsics_prior, focal_known)
        ]
        if len(fits_without) == 1:
            return (
                f"point {fits_without[0] + 1} doesn't agree with the others; "
                "check that it marks the same spot in the picture and on the map"
            )
    return "these points don't agree on a single camera position; check that each pair marks the same spot"
