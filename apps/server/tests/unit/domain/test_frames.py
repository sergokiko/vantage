import math

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pyproj import Transformer

from locator.domain.geo.frames import EnuFrame, Geodetic, ecef_to_geodetic, geodetic_to_ecef, haversine_m

lat_s = st.floats(min_value=-89.9, max_value=89.9)
lon_s = st.floats(min_value=-179.9, max_value=179.9)
h_s = st.floats(min_value=-500.0, max_value=10_000.0)

_TO_ECEF = Transformer.from_crs("EPSG:4979", "EPSG:4978", always_xy=True)


@given(lat_s, lon_s, h_s)
@settings(max_examples=300)
def test_geodetic_to_ecef_matches_pyproj(lat: float, lon: float, h: float) -> None:
    ours = geodetic_to_ecef(lat, lon, h)
    ref = np.array(_TO_ECEF.transform(lon, lat, h))
    assert np.allclose(ours, ref, atol=1e-6)


@given(lat_s, lon_s, h_s)
@settings(max_examples=300)
def test_ecef_round_trip_is_submillimetre(lat: float, lon: float, h: float) -> None:
    lat2, lon2, h2 = ecef_to_geodetic(geodetic_to_ecef(lat, lon, h))
    assert lat2 == pytest.approx(lat, abs=1e-9)
    assert lon2 == pytest.approx(lon, abs=1e-9)
    assert h2 == pytest.approx(h, abs=1e-3)


def test_rejects_out_of_range_coordinates() -> None:
    with pytest.raises(ValueError, match="latitude"):
        Geodetic(91.0, 0.0)
    with pytest.raises(ValueError, match="longitude"):
        Geodetic(0.0, 181.0)


def test_enu_axes_point_east_north_up() -> None:
    frame = EnuFrame(Geodetic(48.2082, 16.3738, 200.0))  # Vienna
    east = frame.local_to_geodetic(np.array([100.0, 0.0, 0.0]))
    north = frame.local_to_geodetic(np.array([0.0, 100.0, 0.0]))
    up = frame.local_to_geodetic(np.array([0.0, 0.0, 100.0]))
    assert east.lon > frame.origin.lon
    assert east.lat == pytest.approx(frame.origin.lat, abs=1e-5)
    assert north.lat > frame.origin.lat
    assert north.lon == pytest.approx(frame.origin.lon, abs=1e-9)
    assert up.height == pytest.approx(300.0, abs=1e-3)


@given(lat_s, lon_s, st.lists(st.floats(-5000, 5000), min_size=3, max_size=3))
def test_enu_round_trip(lat: float, lon: float, xyz: list[float]) -> None:
    frame = EnuFrame(Geodetic(lat, lon, 100.0))
    p = np.array(xyz)
    assert np.allclose(frame.ecef_to_local(frame.local_to_ecef(p)), p, atol=1e-6)


def test_haversine_known_distance() -> None:
    # Stephansdom to the Prater Riesenrad: ~900 m north and ~1.68 km east.
    d = haversine_m(Geodetic(48.2085, 16.3731), Geodetic(48.2166, 16.3958))
    assert d == pytest.approx(math.hypot(900.7, 1684.0), rel=0.01)
