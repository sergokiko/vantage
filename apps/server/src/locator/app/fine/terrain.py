"""Ground height near a point, as opposed to the mesh surface right below it.

Photorealistic 3D tiles are one surface: below a drone it may be a roof or a tree top.
Altitude reasoning ("take-off-relative altitude + ground") needs the open ground the drone
took off from, so the lowest surface within a few tens of metres (a street, a yard) is used.
"""

from __future__ import annotations

import math

import numpy as np

from locator.app.fine.port.reference_scene import SceneView
from locator.domain.geo.frames import EnuFrame, Geodetic

REACH_M = 40.0


def terrain_height(view: SceneView, lat: float, lon: float, reach_m: float = REACH_M) -> float | None:
    """Ellipsoidal height of the lowest mesh surface at and around a point (None outside the mesh)."""
    frame = EnuFrame(Geodetic(lat, lon))
    probes = [(0.0, 0.0)] + [
        (reach * math.cos(a), reach * math.sin(a))
        for reach in (reach_m / 2, reach_m)
        for a in np.linspace(0.0, 2 * math.pi, 8, endpoint=False)
    ]
    heights = []
    for east, north in probes:
        g = frame.local_to_geodetic(np.array([east, north, 0.0]))
        h = view.ground_height(g.lat, g.lon)
        if h is not None:
            heights.append(h)
    return min(heights) if heights else None
