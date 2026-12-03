"""The user-assisted fallback: a pose from a handful of clicked point pairs.

The question asks for 4-6 spots and enables Solve at 4, but the solver needed 6, so 4 or 5 correct
pairs always failed with "these points don't agree on a single camera position".
"""

from __future__ import annotations

import numpy as np
import pytest

from locator.app.manual.solve_from_pairs_service import PairsInconsistentError, SolveFromPairsService
from locator.core.errors import InvalidInputError
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import EnuFrame, Geodetic
from locator.domain.job.input_request import PointPair
from locator.domain.localization.confidence import ConfidencePolicy
from locator.domain.localization.result import Provenance

FRAME = EnuFrame(Geodetic(50.0875, 14.4213, 0.0))  # Prague
LENS = Intrinsics.from_horizontal_fov(4000, 3000, 73.0)
TRUE_POSE = CameraPose.look_at(FRAME, np.array([-220.0, -310.0, 380.0]), np.array([10.0, 30.0, 230.0]))
# Rooftops and street corners spread across the photo, at different heights.
SPOTS = np.array(
    [
        [-60.0, 40.0, 262.0],
        [70.0, 10.0, 230.0],
        [10.0, 140.0, 275.0],
        [-110.0, 150.0, 240.0],
        [120.0, 160.0, 251.0],
        [30.0, -40.0, 231.0],
        [-20.0, 90.0, 290.0],
    ]
)


def _pairs(n: int, *, misclick: int | None = None) -> tuple[PointPair, ...]:
    world = FRAME.local_to_ecef(SPOTS[:n])
    uv, depth = TRUE_POSE.project_ecef(world, LENS)
    assert (depth > 0).all()
    assert (uv >= 0).all()
    assert (uv[:, 0] < LENS.width).all()
    assert (uv[:, 1] < LENS.height).all()
    if misclick is not None:
        uv[misclick] += (420.0, -380.0)  # the right building, the wrong corner
    return tuple(PointPair((float(u), float(v)), Geodetic.from_ecef(w)) for (u, v), w in zip(uv, world, strict=True))


SERVICE = SolveFromPairsService(ConfidencePolicy())


@pytest.mark.parametrize("n", [4, 5])
def test_four_or_five_pairs_with_the_lens_known_solve(n: int) -> None:
    estimate = SERVICE.execute(_pairs(n), LENS, focal_known=True)
    assert estimate.pose.distance_to(TRUE_POSE) < 0.5
    assert estimate.pose.angle_to(TRUE_POSE) < 0.1
    assert estimate.provenance is Provenance.USER_ASSISTED


def test_four_pairs_with_an_assumed_typical_lens_solve() -> None:
    assumed = Intrinsics.from_horizontal_fov(4000, 3000, 75.0)  # the lens is not known, so a typical one is used
    estimate = SERVICE.execute(_pairs(4), assumed, focal_known=False)
    assert estimate.pose.distance_to(TRUE_POSE) < 25.0


def test_six_pairs_estimate_the_lens_too() -> None:
    guess = Intrinsics.from_horizontal_fov(4000, 3000, 90.0)
    estimate = SERVICE.execute(_pairs(6), guess, focal_known=False)
    assert estimate.intrinsics.hfov_deg == pytest.approx(LENS.hfov_deg, abs=1.0)
    assert estimate.pose.distance_to(TRUE_POSE) < 2.0


def test_one_misclick_among_seven_is_outvoted() -> None:
    estimate = SERVICE.execute(_pairs(7, misclick=2), LENS, focal_known=True)
    assert estimate.pose.distance_to(TRUE_POSE) < 0.5


def test_four_pairs_that_disagree_are_refused() -> None:
    with pytest.raises(PairsInconsistentError, match="don't agree on a single camera position"):
        SERVICE.execute(_pairs(4, misclick=1), LENS, focal_known=True)


def test_the_pair_that_does_not_fit_is_named() -> None:
    with pytest.raises(PairsInconsistentError, match="point 3 doesn't agree with the others"):
        SERVICE.execute(_pairs(5, misclick=2), LENS, focal_known=True)


def test_fewer_than_four_pairs_are_refused() -> None:
    with pytest.raises(InvalidInputError):
        SERVICE.execute(_pairs(3), LENS, focal_known=True)
