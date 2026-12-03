"""How far the search reaches, and with which lens, when the vision model describes the camera.

A drone a few hundred metres from its subject, with its ~75 degree lens, is the usual case. A
skyline zoomed in from kilometres away (London: 2 km, 24 degrees) was out of reach: the 3D city
was loaded 1.25 km around the anchor, farther cameras were rejected, and no lens under 40 degrees
was tried.
"""

from __future__ import annotations

from locator.app.fine.localize_image_service import (
    MAX_SCENE_RADIUS_M,
    is_other_lens,
    scene_radius,
    with_assumed_lens,
)
from locator.app.fine.pose_solver import DEFAULT_HFOV_GRID
from locator.domain.geo.frames import Geodetic
from locator.domain.localization.region import Region, RegionSource
from locator.domain.localization.view_hints import ViewHints

GHERKIN = Region(Geodetic(51.51448, -0.08031), 350.0, "30 St Mary Axe", RegionSource.LANDMARK, 0.93)


def test_a_drone_near_its_subject_keeps_the_usual_area() -> None:
    assert scene_radius(GHERKIN, None, 900.0) == 1250.0
    assert scene_radius(GHERKIN, ViewHints(distance_m=300.0), 900.0) == 1250.0


def test_a_far_shot_reaches_twice_the_model_s_distance() -> None:
    assert scene_radius(GHERKIN, ViewHints(distance_m=1300.0), 900.0) == 2900.0  # the camera was 2.0 km away
    assert scene_radius(GHERKIN, ViewHints(distance_m=20_000.0), 900.0) == MAX_SCENE_RADIUS_M


def test_a_far_shot_without_a_field_of_view_is_taken_as_zoomed_in() -> None:
    far = ViewHints(heading_deg=235.0, distance_m=1300.0)
    assert with_assumed_lens(far, focal_known=False).hfov_deg == 30.0
    assert with_assumed_lens(far, focal_known=True).hfov_deg is None  # the photo's own lens is known
    assert with_assumed_lens(ViewHints(distance_m=300.0), focal_known=False).hfov_deg is None
    told = ViewHints(distance_m=1300.0, hfov_deg=70.0)
    assert with_assumed_lens(told, focal_known=False) == told  # the model's own estimate stands


def test_only_a_clearly_different_lens_is_tried_besides_the_photo_s_own() -> None:
    assert is_other_lens(30.0, 78.0)
    assert not is_other_lens(70.0, 78.0)
    assert not is_other_lens(None, 78.0)


def test_the_lens_search_reaches_zoomed_in_views() -> None:
    assert min(DEFAULT_HFOV_GRID) <= 20
    assert max(DEFAULT_HFOV_GRID) >= 110
