"""EGM96 geoid undulation through PROJ, using a vendored grid.

pyproj does not ship geoid grids; without one, a vertical transformation can
silently become a no-op. ``only_best=True`` makes PROJ fail loudly instead.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pyproj
from pyproj import Transformer
from pyproj.exceptions import ProjError

from locator.core.errors import AppError

GRID_FILE = "us_nga_egm96_15.tif"


class GeoidUnavailableError(AppError):
    code = "geoid_unavailable"


class PyprojGeoid:
    def __init__(self, grid_dir: Path) -> None:
        if not (grid_dir / GRID_FILE).is_file():
            raise GeoidUnavailableError(f"EGM96 grid missing: {grid_dir / GRID_FILE}")
        pyproj.datadir.append_data_dir(str(grid_dir))
        try:
            self._to_msl = Transformer.from_crs("EPSG:4979", "EPSG:4326+5773", always_xy=True, only_best=True)
        except ProjError as exc:
            raise GeoidUnavailableError(f"PROJ cannot use the EGM96 grid: {exc}") from exc

    @lru_cache(maxsize=4096)  # noqa: B019 - one instance per process; rounding keeps the cache small
    def _cached(self, lat: float, lon: float) -> float:
        _, _, msl = self._to_msl.transform(lon, lat, 0.0, errcheck=True)
        return -float(msl)

    def undulation(self, lat: float, lon: float) -> float:
        return self._cached(round(lat, 4), round(lon, 4))
