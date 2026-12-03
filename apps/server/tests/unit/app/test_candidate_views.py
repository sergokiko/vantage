"""Where the first virtual cameras go when the vision model described the viewpoint.

Seen on a real photo of Charles Bridge: the bridge geocoded to its far end, outside the
picture, so cameras aimed at that point never matched; the model's heading, height and the
other landmarks it named put a camera close enough to converge.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from locator.app.fine.candidate_views import HintGrid, SweepGrid, hinted_candidates, sweep_candidates
from locator.domain.geo.frames import EnuFrame, Geodetic
from locator.domain.localization.view_hints import ViewHints

FRAME = EnuFrame(Geodetic(50.087, 14.41, 0.0))
SUBJECT = np.array([0.0, 0.0, 15.0])


def _at(east: float, north: float) -> Geodetic:
    return FRAME.local_to_geodetic(np.array([east, north, 0.0]))


def _eye(hints: ViewHints) -> np.ndarray:
    first = hinted_candidates(FRAME, hints, SUBJECT, 0.0)[0]
    position, _ = first.pose.in_frame(FRAME)
    return position


def _bearing(eye: np.ndarray, east: float, north: float) -> float:
    return math.degrees(math.atan2(east - eye[0], north - eye[1])) % 360.0


def test_without_a_heading_the_rings_do_the_work() -> None:
    assert hinted_candidates(FRAME, ViewHints(altitude_m=70.0, landmarks=(_at(0, 0),)), SUBJECT, 0.0) == []


def test_the_camera_stands_the_model_distance_short_of_the_subject_facing_its_heading() -> None:
    hints = ViewHints(heading_deg=180.0, altitude_m=70.0, distance_m=200.0, landmarks=(_at(0, 0),))
    candidates = hinted_candidates(FRAME, hints, SUBJECT, 0.0)
    first = candidates[0]
    position, _ = first.pose.in_frame(FRAME)
    reach = math.sqrt(200.0**2 - 70.0**2)
    assert position == pytest.approx([0.0, reach, 70.0], abs=1.0)  # north of a subject seen facing south
    hpr = first.pose.hpr()
    assert hpr.heading == pytest.approx(180.0, abs=0.5)
    assert hpr.pitch == pytest.approx(-math.degrees(math.atan2(70.0, reach)), abs=0.5)
    grid = HintGrid()
    assert len(candidates) == 5 * len(grid.heading_offsets_deg) * len(grid.pitch_offsets_deg)


def test_the_camera_centres_on_what_the_model_saw_not_on_one_geocoded_point() -> None:
    # As on the Charles Bridge photo: the subject's geocoded point is the far end of a long bridge,
    # off to one side; the other landmarks the model named lie east of it. Facing south, the camera
    # shifts east and frames those, letting the one stray point fall outside the view.
    stray, others = (0, 0), ((250, -250), (300, -600), (450, -900))
    eye = _eye(
        ViewHints(
            heading_deg=180.0, altitude_m=70.0, distance_m=200.0, landmarks=tuple(_at(*p) for p in (stray, *others))
        )
    )
    assert eye[0] > 100.0
    assert all(abs(_bearing(eye, *p) - 180.0) < 40.0 for p in others)  # inside an 80-degree view


def test_landmarks_of_another_guess_far_away_are_ignored() -> None:
    near = ViewHints(heading_deg=180.0, distance_m=200.0, landmarks=(_at(0, 0),))
    with_far = ViewHints(heading_deg=180.0, distance_m=200.0, landmarks=(_at(0, 0), _at(-20_000, -30_000)))
    assert _eye(with_far) == pytest.approx(_eye(near), abs=0.5)


def test_without_a_field_of_view_the_photo_s_own_lens_is_used() -> None:
    hints = ViewHints(heading_deg=180.0, altitude_m=70.0, distance_m=200.0, landmarks=(_at(0, 0),))
    assert all(c.hfov_deg is None for c in hinted_candidates(FRAME, hints, SUBJECT, 0.0))


def test_a_far_shot_goes_on_an_arc_around_where_the_model_looked() -> None:
    """The London Eye from 1.7 km: the model said heading 250, the camera faced 227. At that distance
    the error puts the camera 760 m to the side; cameras swung around the subject, each aimed at it,
    land near the real one, at the model's distance or 25% nearer or 35% farther."""
    hints = ViewHints(heading_deg=250.0, altitude_m=180.0, distance_m=1800.0, landmarks=(_at(0, 0),), hfov_deg=35.0)
    candidates = hinted_candidates(FRAME, hints, SUBJECT, 0.0)
    grid = HintGrid()
    assert len(candidates) == (
        len(grid.arc_offsets_deg) * len(grid.arc_distance_factors) * len(grid.arc_pitch_offsets_deg)
    )
    assert {c.hfov_deg for c in candidates} == {35.0}
    reach = math.sqrt(1800.0**2 - 180.0**2)
    for c in candidates:
        position, _ = c.pose.in_frame(FRAME)
        heading = c.pose.hpr().heading
        assert _bearing(position, 0.0, 0.0) == pytest.approx(heading, abs=0.5)  # aimed at the subject
        ratio = float(np.hypot(*position[:2])) / reach
        assert min(abs(ratio - f) for f in grid.arc_distance_factors) < 0.01
    headings = sorted({round(c.pose.hpr().heading) for c in candidates})
    assert headings == [218, 226, 234, 242, 250, 258, 266, 274, 282]  # 227 is within 4 degrees of one
    first = candidates[0]
    assert first.pose.hpr().heading == pytest.approx(250.0, abs=0.5)  # the model's own guess first
    assert first.pose.hpr().pitch == pytest.approx(-math.degrees(math.atan2(180.0, reach)), abs=0.5)


def test_a_nearby_wide_shot_keeps_turning_in_place() -> None:
    hints = ViewHints(heading_deg=180.0, altitude_m=70.0, distance_m=200.0, landmarks=(_at(0, 0),), hfov_deg=75.0)
    candidates = hinted_candidates(FRAME, hints, SUBJECT, 0.0)
    grid = HintGrid()
    assert len(candidates) == 5 * len(grid.heading_offsets_deg) * len(grid.pitch_offsets_deg)
    assert {c.hfov_deg for c in candidates} == {75.0}


def test_the_wide_search_goes_all_round_the_subject_nearer_and_farther_with_other_lenses() -> None:
    """When the first search found nothing: the model may be more than 32 degrees off, more than a
    third off in distance, wrong about the lens, or have said nothing. Every camera aims at the subject."""
    hints = ViewHints(heading_deg=250.0, altitude_m=180.0, distance_m=1800.0, landmarks=(_at(0, 0),), hfov_deg=35.0)
    grid = SweepGrid(max_candidates=10_000)
    candidates = sweep_candidates(FRAME, SUBJECT, 0.0, hints, grid)
    assert len(candidates) == 24 * len(grid.distance_factors) * 4  # 4 lenses: the model's, own, 45, 28
    assert {round(c.pose.hpr().heading) % 360 for c in candidates} == set(range(0, 360, 15))
    assert {c.hfov_deg for c in candidates} == {35.0, None, 45.0, 28.0}
    distances = {round(float(np.hypot(*c.pose.in_frame(FRAME)[0][:2]))) for c in candidates}
    assert distances == {round(1800.0 * f) for f in grid.distance_factors}
    for c in candidates:
        position, _ = c.pose.in_frame(FRAME)
        off = (_bearing(position, 0.0, 0.0) - c.pose.hpr().heading + 180.0) % 360.0 - 180.0
        assert abs(off) < 0.5  # aimed at the subject
    first = candidates[0]
    assert round(first.pose.hpr().heading) == 255  # nearest the model's direction (every 15 degrees)
    assert first.hfov_deg == 35.0


def test_the_wide_search_is_capped_likeliest_first() -> None:
    hints = ViewHints(heading_deg=90.0, distance_m=1000.0)
    candidates = sweep_candidates(FRAME, SUBJECT, 0.0, hints, SweepGrid(max_candidates=40))
    assert len(candidates) == 40
    offsets = [abs((c.pose.hpr().heading - 90.0 + 180.0) % 360.0 - 180.0) for c in candidates]
    assert offsets[0] < 1.0  # the model's direction first
    assert max(offsets) <= 90.0  # the far side of the subject comes last, if at all


def test_without_hints_the_wide_search_tries_set_distances() -> None:
    candidates = sweep_candidates(FRAME, SUBJECT, 0.0, None, SweepGrid(max_candidates=10_000))
    distances = {round(float(np.hypot(*c.pose.in_frame(FRAME)[0][:2]))) for c in candidates}
    assert distances == {300, 600, 1200, 2400}
    assert {c.hfov_deg for c in candidates} == {None, 45.0, 28.0}
