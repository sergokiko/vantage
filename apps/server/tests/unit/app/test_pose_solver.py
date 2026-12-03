import numpy as np
import pytest

from locator.app.fine.pose_solver import inlier_coverage, solve_pnp
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import EnuFrame, Geodetic

FRAME = EnuFrame(Geodetic(50.0875, 14.4213, 0.0))  # Prague
TRUE_K = Intrinsics.from_horizontal_fov(1024, 768, 73.0)
TRUE_POSE = CameraPose.look_at(FRAME, np.array([-220.0, -310.0, 380.0]), np.array([10.0, 30.0, 230.0]))


def _scene(n: int, noise_px: float, outlier_ratio: float, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    local = np.c_[rng.uniform(-150, 150, n), rng.uniform(-100, 200, n), rng.uniform(200, 300, n)]  # a city block
    world = FRAME.local_to_ecef(local)
    uv, depth = TRUE_POSE.project_ecef(world, TRUE_K)
    keep = (depth > 0) & (uv[:, 0] > 0) & (uv[:, 0] < 1024) & (uv[:, 1] > 0) & (uv[:, 1] < 768)
    uv, world = uv[keep], world[keep]
    uv = uv + rng.normal(0, noise_px, uv.shape)
    n_out = int(len(uv) * outlier_ratio)
    uv[:n_out] = rng.uniform([0, 0], [1024, 768], (n_out, 2))
    return uv, world


def test_known_focal_recovers_the_pose() -> None:
    px, world = _scene(300, 0.5, 0.3)
    sol = solve_pnp(px, world, TRUE_K, FRAME, focal_known=True)
    assert sol is not None
    assert sol.pose.distance_to(TRUE_POSE) < 0.5
    assert sol.pose.angle_to(TRUE_POSE) < 0.1
    assert sol.median_error_px < 1.0


def test_unknown_focal_is_estimated() -> None:
    px, world = _scene(400, 0.7, 0.35, seed=3)
    guess = Intrinsics.from_horizontal_fov(1024, 768, 90.0)  # deliberately wrong
    sol = solve_pnp(px, world, guess, FRAME, focal_known=False)
    assert sol is not None
    assert sol.intrinsics.hfov_deg == pytest.approx(TRUE_K.hfov_deg, abs=0.5)
    assert sol.pose.distance_to(TRUE_POSE) < 2.0
    assert sol.pose.angle_to(TRUE_POSE) < 0.3
    # inliers should be (almost) exactly the non-outliers
    assert sol.inlier_count >= 0.6 * len(px)


def test_too_few_points_returns_none() -> None:
    px, world = _scene(5, 0.0, 0.0)
    assert solve_pnp(px[:5], world[:5], TRUE_K, FRAME, focal_known=True) is None


def test_pure_noise_does_not_produce_a_confident_pose() -> None:
    rng = np.random.default_rng(1)
    px = rng.uniform([0, 0], [1024, 768], (200, 2))
    world = FRAME.local_to_ecef(
        np.c_[rng.uniform(-100, 100, 200), rng.uniform(-100, 100, 200), rng.uniform(0, 50, 200)]
    )
    sol = solve_pnp(px, world, TRUE_K, FRAME, focal_known=True)
    assert sol is None or sol.inlier_count < 30


def test_coverage() -> None:
    corners = np.array([[0, 0], [100, 0], [100, 100], [0, 100]], dtype=float)
    assert inlier_coverage(corners, 200, 100) == pytest.approx(0.5)
    assert inlier_coverage(corners[:2], 200, 100) == 0.0
