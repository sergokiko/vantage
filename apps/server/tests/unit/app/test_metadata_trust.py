"""Which tags to believe when a real drone photo's tags contradict each other.

Both rules come from checking real Wikimedia Commons DJI photos against Google's 3D tiles:
rendering the mesh from each candidate pose showed which tag matched the picture.
"""

from __future__ import annotations

import pytest

from locator.app.metadata.altitude import resolve_altitude
from locator.app.metadata.extract_metadata_service import camera_orientation
from locator.domain.camera.conventions import HeadingPitchRoll
from locator.domain.media.capture import AltitudeReference, CaptureMetadata, ReportedAltitude
from tests.fakes import FakeGeoid


def _photo(model: str, gimbal_yaw: float | None, flight_yaw: float | None) -> CaptureMetadata:
    return CaptureMetadata(
        make="DJI",
        model=model,
        lat=-6.138,
        lon=106.814,
        gimbal=None if gimbal_yaw is None else HeadingPitchRoll(gimbal_yaw, -30.2),
        flight_yaw=flight_yaw,
    )


def test_a_consumer_camera_cannot_look_far_off_the_compass_heading() -> None:
    hpr, warning = camera_orientation(_photo("FC3582", 174.8, -16.6))  # a Mini 3 Pro tag 191 degrees off
    assert hpr.heading == pytest.approx(343.4)
    assert hpr.pitch == pytest.approx(-30.2)  # the gimbal's pitch is still used
    assert warning is not None
    assert "compass heading is used" in warning


def test_small_gimbal_offsets_are_believed() -> None:
    hpr, warning = camera_orientation(_photo("FC3582", -109.9, -104.4))
    assert hpr.heading == pytest.approx(-109.9)  # the gimbal tag, as given
    assert warning is None


def test_cameras_with_a_free_yaw_axis_keep_their_gimbal_yaw() -> None:
    hpr, warning = camera_orientation(_photo("ZH20T", 90.0, 0.0))  # Zenmuse on a Matrice: turns freely
    assert hpr.heading == pytest.approx(90.0)
    assert warning is None


def test_without_gimbal_tags_the_compass_heading_and_a_typical_pitch_are_assumed() -> None:
    hpr, warning = camera_orientation(_photo("FC7303", None, 62.7))
    assert (hpr.heading, hpr.pitch) == (pytest.approx(62.7), pytest.approx(-30.0))
    assert warning is None


ALTITUDES = (
    ReportedAltitude(83.7, AltitudeReference.MEAN_SEA_LEVEL, "XMP drone-dji:AbsoluteAltitude"),
    ReportedAltitude(115.4, AltitudeReference.TAKEOFF, "XMP drone-dji:RelativeAltitude"),
)


def test_relative_altitude_wins_when_the_absolute_one_disagrees_with_the_ground() -> None:
    geoid = FakeGeoid()  # undulation 45 m
    # A Berlin photo: absolute altitude -> 40 m above the 3D ground, relative altitude 115 m.
    resolved = resolve_altitude(ALTITUDES, 52.5, 13.38, geoid, ground_ellipsoid_m=88.7)
    assert resolved is not None
    assert resolved.report.ellipsoid_m == pytest.approx(88.7 + 115.4)
    assert any("using the relative one" in w for w in resolved.warnings)


def test_absolute_altitude_is_kept_when_it_agrees_with_the_ground() -> None:
    resolved = resolve_altitude(ALTITUDES, 52.5, 13.38, FakeGeoid(), ground_ellipsoid_m=128.7 - 115.0)
    assert resolved is not None
    assert resolved.report.ellipsoid_m == pytest.approx(83.7 + 45.0)
    assert resolved.warnings == ()


def test_without_the_ground_the_absolute_altitude_is_all_there_is() -> None:
    resolved = resolve_altitude(ALTITUDES, 52.5, 13.38, FakeGeoid())
    assert resolved is not None
    assert resolved.report.ellipsoid_m == pytest.approx(83.7 + 45.0)


class RoofView:
    """Street level 200 m; a 60 m tall building within 15 m of (48.2, 16.37)."""

    def ground_height(self, lat: float, lon: float) -> float | None:
        from locator.domain.geo.frames import Geodetic, haversine_m

        return 260.0 if haversine_m(Geodetic(lat, lon), Geodetic(48.2, 16.37)) < 15 else 200.0


def test_the_ground_a_drone_took_off_from_is_not_the_roof_below_it() -> None:
    from locator.app.fine.terrain import terrain_height

    assert RoofView().ground_height(48.2, 16.37) == 260.0
    assert terrain_height(RoofView(), 48.2, 16.37) == pytest.approx(200.0)  # type: ignore[arg-type]
