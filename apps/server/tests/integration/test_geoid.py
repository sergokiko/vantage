from pathlib import Path

import pytest

from locator.i12e.geoid.pyproj.pyproj_geoid import GeoidUnavailableError, PyprojGeoid

GRID_DIR = Path(__file__).resolve().parents[2] / "data" / "proj"


@pytest.fixture(scope="module")
def geoid() -> PyprojGeoid:
    return PyprojGeoid(GRID_DIR)


@pytest.mark.parametrize(
    ("lat", "lon", "expected", "tol"),
    [
        (0.0, 0.0, 17.16, 0.05),  # textbook EGM96 value at the origin
        (48.2082, 16.3738, 44.6, 1.0),  # Vienna: the ~45 m the handoff warns about
        (40.7128, -74.0060, -32.8, 1.0),  # New York
        (-8.0, 147.0, 84.2, 1.5),  # New Guinea: the global high (~+85 m)
        (5.0, 78.0, -104.0, 4.0),  # Indian Ocean: the global low (~-106 m)
    ],
)
def test_known_undulations(geoid: PyprojGeoid, lat: float, lon: float, expected: float, tol: float) -> None:
    assert geoid.undulation(lat, lon) == pytest.approx(expected, abs=tol)


def test_missing_grid_fails_loudly(tmp_path: Path) -> None:
    with pytest.raises(GeoidUnavailableError):
        PyprojGeoid(tmp_path)
