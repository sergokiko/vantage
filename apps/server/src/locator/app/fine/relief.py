"""Does the 3D reference model buildings, or only show them in an aerial photo on the ground?

Google models buildings in 3D in many cities. Elsewhere its tiles drape an aerial photo over the
terrain. Measured over 300 m (the 90th percentile of the height above the lowest surface within
~40 m):
  - modelled: Hong Kong's Central rises 108 m, Vienna's Heldenplatz 29 m, a Warsaw housing estate
    16 m, a Mountain View suburb 9 m, the village of Perouges 8 m;
  - draped: Lviv's Old Town 2.7 m, the area around a Lviv church 1.2 m, Kyiv's Maidan 2.4 m.

On a flat reference a photo looking steeply down can still match, because roofs, streets and trees
are in the aerial photo. A view across a skyline does not match. Point pairs must then be on the
ground: on the map, a tower top is only a picture of a tower lying on the street.
"""

from __future__ import annotations

import math

import numpy as np
from scipy.ndimage import minimum_filter

from locator.app.fine.port.reference_scene import SceneView
from locator.domain.camera.conventions import HeadingPitchRoll
from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import Geodetic

FLAT_RELIEF_M = 4.5  # the draped cities measured below 3 m, the least built-up modelled place 8 m
SPAN_M = 300.0
SAMPLES = 64  # ~4.7 m apart
GROUND_WINDOW_M = 42.0  # the lowest surface this close counts as the ground: a street, a yard
LOOK_DOWN_FROM_M = 3_000.0  # high enough for an almost orthographic view
MIN_COVERAGE = 0.5


def relief_m(view: SceneView, center: Geodetic) -> float | None:
    """How far the reference stands above its local ground around ``center`` (90th percentile, metres).

    None where the mesh does not cover the area.
    """
    ground = view.ground_height(center.lat, center.lon)
    if ground is None:
        return None
    hfov = math.degrees(2.0 * math.atan(SPAN_M / 2.0 / LOOK_DOWN_FROM_M))
    k = Intrinsics.from_horizontal_fov(SAMPLES, SAMPLES, hfov)
    eye = Geodetic(center.lat, center.lon, ground + LOOK_DOWN_FROM_M)
    rendered = view.render(CameraPose.from_geodetic_hpr(eye, HeadingPitchRoll(0.0, -90.0)), k)

    u, v = np.meshgrid(np.arange(SAMPLES) + 0.5, np.arange(SAMPLES) + 0.5)
    points, hit = rendered.lift(np.c_[u.ravel(), v.ravel()])
    if hit.mean() < MIN_COVERAGE:
        return None
    heights = np.full(SAMPLES * SAMPLES, np.inf)
    heights[hit] = view.frame.ecef_to_local(points[hit])[:, 2]
    surface = heights.reshape(SAMPLES, SAMPLES)
    window = max(3, round(GROUND_WINDOW_M / (SPAN_M / SAMPLES)) | 1)
    local_ground = minimum_filter(surface, size=window, mode="nearest")
    above = (surface - local_ground)[np.isfinite(surface)]
    return float(np.percentile(above, 90))


def is_flat(relief: float | None) -> bool:
    return relief is not None and relief < FLAT_RELIEF_M
