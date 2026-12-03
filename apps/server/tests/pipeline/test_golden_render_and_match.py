"""Golden end-to-end test of render-and-match on a synthetic city with known ground truth.

The query "photo" is rendered from a known pose at full LOD and then degraded
(colour/contrast shift, blur, noise, JPEG) so it is not pixel-identical to anything
the reference renders. The anchor is offset from the truth, the focal length is
unknown, and the search must find and refine the pose.
"""

from __future__ import annotations

import io
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageFilter

from locator.app.fine.candidate_views import HintGrid
from locator.app.fine.localize_image_service import FineSettings, LocalizeImageService
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import Geodetic
from locator.domain.localization.confidence import ConfidencePolicy
from locator.domain.localization.region import Region, RegionSource
from locator.domain.localization.view_hints import ViewHints
from locator.i12e.matching.kornia.lightglue_matcher import LightGlueMatcher
from locator.i12e.tiles.local_tileset_source import LocalTilesetSource
from locator.i12e.tiles.synthetic.synthetic_city import SyntheticCityConfig, write_synthetic_tileset
from locator.i12e.tiles.tiles_reference_scene import TilesReferenceScene
from locator.i12e.tiles.tileset_traverser import LodPolicy

pytestmark = pytest.mark.slow

CFG = SyntheticCityConfig()


def degrade(img: np.ndarray, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    x = img.astype(np.float32)
    x = (x - 128) * 0.85 + 128 + np.array([12, -6, -14])  # warmer, lower contrast
    x = 255 * (np.clip(x, 0, 255) / 255) ** 0.9
    pil = Image.fromarray(np.clip(x, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))
    x = np.asarray(pil, dtype=np.float32) + rng.normal(0, 4, img.shape)
    buf = io.BytesIO()
    Image.fromarray(np.clip(x, 0, 255).astype(np.uint8)).save(buf, "JPEG", quality=70)
    return np.asarray(Image.open(buf).convert("RGB"))


@pytest.fixture(scope="module")
def tileset(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_synthetic_tileset(CFG, tmp_path_factory.mktemp("golden_city"))


@pytest.fixture(scope="module")
def matcher() -> LightGlueMatcher:
    return LightGlueMatcher("aliked", device="cpu")


# (camera eye, look-at target, rough pin) in the city's local frame, metres above street level.
CASES = {
    "oblique, pin 120 m off": ([140.0, -260.0, 170.0], [20.0, 10.0, 5.0], [-60.0, 90.0]),
    "the demo photo, pin near the subject": ([-210.0, -280.0, 165.0], [-28.0, -29.0, 0.0], [40.0, 60.0]),
    "the demo photo, pin 260 m off": ([-210.0, -280.0, 165.0], [-28.0, -29.0, 0.0], [230.0, 20.0]),
    "low and shallow, looking across the city": ([250.0, 120.0, 120.0], [0.0, 0.0, 10.0], [-30.0, -50.0]),
}


@pytest.mark.parametrize("case", list(CASES))
def test_recovers_the_camera(case: str, tileset: Path, matcher: LightGlueMatcher, tmp_path: Path) -> None:
    eye, target, pin = CASES[case]
    scene = TilesReferenceScene(lambda: LocalTilesetSource(tileset), policy=LodPolicy(near_error_m=1.0))
    g = CFG.origin.height
    with scene.open(CFG.origin, 1500.0) as view:
        truth = CameraPose.look_at(
            view.frame, np.array([eye[0], eye[1], g + eye[2]]), np.array([target[0], target[1], g + target[2]])
        )
        true_k = Intrinsics.from_horizontal_fov(1600, 1200, 71.0)
        photo = degrade(view.render(truth, true_k).image)

        anchor = view.frame.local_to_geodetic(np.array([pin[0], pin[1], g]))
        region = Region(anchor, 300.0, "synthetic anchor", RegionSource.USER_PIN)
        service = LocalizeImageService(None, matcher, ConfidencePolicy(), settings=FineSettings())  # type: ignore[arg-type]
        start = time.monotonic()
        # focal length unknown and the guess deliberately wrong
        outcome = service.anchor(photo, region, Intrinsics.from_horizontal_fov(1600, 1200, 80.0), view=view)
        elapsed = time.monotonic() - start
        true_g = truth.geodetic
        mesh_below = view.ground_height(true_g.lat, true_g.lon)  # a roof, if the drone hovers over one

    assert outcome.estimate is not None, outcome.notes
    pos_err = outcome.estimate.pose.distance_to(truth)
    rot_err = outcome.estimate.pose.angle_to(truth)
    Image.fromarray(outcome.debug_images["overlay"]).save(tmp_path / "overlay.jpg")
    print(
        f"\n{case}: position error {pos_err:.2f} m, rotation error {rot_err:.3f} deg, "
        f"hfov {outcome.estimate.intrinsics.hfov_deg:.2f}, {outcome.quality}, "
        f"{outcome.candidates_tried} candidates, {elapsed:.1f}s"
    )
    assert outcome.accepted
    assert not outcome.flat_reference  # its buildings are modelled in 3D
    assert pos_err < 1.5
    assert rot_err < 0.3
    assert outcome.estimate.intrinsics.hfov_deg == pytest.approx(71.0, abs=0.5)
    assert elapsed < 60.0
    assert outcome.estimate.altitude is not None
    assert mesh_below is not None
    assert outcome.estimate.altitude.agl_m == pytest.approx(true_g.height - mesh_below, abs=2.0)
    assert isinstance(outcome.estimate.look_at, Geodetic)


def test_the_vision_models_hints_find_a_camera_that_looks_past_the_anchor(
    tileset: Path, matcher: LightGlueMatcher
) -> None:
    """The anchor is outside the picture (a long landmark geocoded to its far end); the model's
    heading, height, distance and the other landmarks it saw lead the search straight to the camera.
    Here the rings get there too, after 60 viewpoints; on the real Charles Bridge photo they never did."""
    eye, target = [250.0, 120.0, 120.0], [0.0, 0.0, 10.0]  # facing ~244 degrees, 22 degrees down
    anchor_xy = [-150.0, 350.0]  # ~56 degrees off the view axis
    seen_xy = [anchor_xy, [0.0, 0.0], [-100.0, -80.0], [60.0, -150.0], [-50.0, 100.0]]
    scene = TilesReferenceScene(lambda: LocalTilesetSource(tileset), policy=LodPolicy(near_error_m=1.0))
    g = CFG.origin.height
    with scene.open(CFG.origin, 1500.0) as view:
        truth = CameraPose.look_at(
            view.frame, np.array([eye[0], eye[1], g + eye[2]]), np.array([target[0], target[1], g + target[2]])
        )
        photo = degrade(view.render(truth, Intrinsics.from_horizontal_fov(1600, 1200, 71.0)).image, seed=3)

        def at(xy: list[float]) -> Geodetic:
            return view.frame.local_to_geodetic(np.array([xy[0], xy[1], g]))

        region = Region(at(anchor_xy), 300.0, "a long landmark's far end", RegionSource.LANDMARK, 0.9)
        hints = ViewHints(heading_deg=250.0, altitude_m=105.0, distance_m=320.0, landmarks=tuple(map(at, seen_xy)))
        service = LocalizeImageService(None, matcher, ConfidencePolicy())  # type: ignore[arg-type]
        outcome = service.anchor(
            photo, region, Intrinsics.from_horizontal_fov(1600, 1200, 80.0), view=view, hints=hints
        )

    assert outcome.estimate is not None, outcome.notes
    assert outcome.accepted
    assert outcome.candidates_tried <= len(HintGrid().heading_offsets_deg) * len(HintGrid().pitch_offsets_deg) * 5
    assert outcome.estimate.pose.distance_to(truth) < 1.5
    assert outcome.estimate.pose.angle_to(truth) < 0.3


def test_a_zoomed_in_view_from_far_outside_the_city_is_found_with_the_model_s_lens(
    tileset: Path, matcher: LightGlueMatcher
) -> None:
    """London: the City's towers zoomed in from 2 km away with a 24 degree lens. The usual search (a
    wide drone lens, cameras within 1.25 km of the anchor, no lens under 40 degrees) never got there;
    the model's field of view and distance do, even though both are rough."""
    eye, target = [880.0, 1120.0, 230.0], [0.0, 0.0, 30.0]  # 1.42 km away, facing ~218 degrees
    scene = TilesReferenceScene(lambda: LocalTilesetSource(tileset), policy=LodPolicy(near_error_m=1.0))
    g = CFG.origin.height
    with scene.open(CFG.origin, 2000.0) as view:
        truth = CameraPose.look_at(
            view.frame, np.array([eye[0], eye[1], g + eye[2]]), np.array([target[0], target[1], g + target[2]])
        )
        photo = degrade(view.render(truth, Intrinsics.from_horizontal_fov(1600, 900, 24.0)).image, seed=5)
        anchor = view.frame.local_to_geodetic(np.array([0.0, 0.0, g]))
        region = Region(anchor, 300.0, "the tallest tower", RegionSource.LANDMARK, 0.9)
        # The model's estimates are rough, as on the real London photos: distance 30% short, heading
        # 23 degrees off (the London Eye: 250 for 227), lens 30 degrees for 24.
        hints = ViewHints(heading_deg=241.0, altitude_m=180.0, distance_m=1000.0, landmarks=(anchor,), hfov_deg=30.0)
        service = LocalizeImageService(None, matcher, ConfidencePolicy())  # type: ignore[arg-type]
        outcome = service.anchor(photo, region, Intrinsics.from_horizontal_fov(1600, 900, 78.0), view=view, hints=hints)

    assert outcome.estimate is not None, outcome.notes
    print(f"\nzoomed in from afar: {outcome.quality}, {outcome.candidates_tried} candidates")
    assert outcome.accepted
    assert outcome.estimate.intrinsics.hfov_deg == pytest.approx(24.0, abs=0.5)
    assert outcome.estimate.pose.distance_to(truth) < 10.0  # along a 1.4 km line of sight
    assert outcome.estimate.pose.angle_to(truth) < 0.3


def test_when_the_model_s_direction_is_completely_wrong_the_wider_search_still_finds_the_camera(
    tileset: Path, matcher: LightGlueMatcher
) -> None:
    """The first search goes where the model's hints point (here: the far side of the city, 180 degrees
    off). Instead of asking the user for point pairs, a second, wider search goes all round the subject,
    nearer and farther, with other lenses. The usual rings are switched off to isolate it."""
    eye, target = [880.0, 1120.0, 230.0], [0.0, 0.0, 30.0]  # 1.42 km away, facing ~218 degrees
    scene = TilesReferenceScene(lambda: LocalTilesetSource(tileset), policy=LodPolicy(near_error_m=1.0))
    g = CFG.origin.height
    with scene.open(CFG.origin, 2500.0) as view:
        truth = CameraPose.look_at(
            view.frame, np.array([eye[0], eye[1], g + eye[2]]), np.array([target[0], target[1], g + target[2]])
        )
        photo = degrade(view.render(truth, Intrinsics.from_horizontal_fov(1600, 900, 24.0)).image, seed=7)
        anchor = view.frame.local_to_geodetic(np.array([0.0, 0.0, g]))
        region = Region(anchor, 300.0, "the tallest tower", RegionSource.LANDMARK, 0.9)
        hints = ViewHints(heading_deg=38.0, altitude_m=200.0, distance_m=1400.0, landmarks=(anchor,), hfov_deg=30.0)
        service = LocalizeImageService(None, matcher, ConfidencePolicy(), settings=FineSettings(max_candidates=0))  # type: ignore[arg-type]
        outcome = service.anchor(photo, region, Intrinsics.from_horizontal_fov(1600, 900, 78.0), view=view, hints=hints)

    assert outcome.estimate is not None, outcome.notes
    print(f"\nwide search: {outcome.quality}, {outcome.candidates_tried} candidates, {outcome.notes}")
    assert "searched wider" in outcome.notes
    assert outcome.accepted
    assert outcome.estimate.pose.distance_to(truth) < 10.0
    assert outcome.estimate.pose.angle_to(truth) < 0.3
