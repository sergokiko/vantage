"""What a vision model read off a picture about where the camera stood.

Rough by nature (a heading to tens of degrees, heights and distances to tens of percent), but
enough to place the first virtual cameras of the 3D search near the real viewpoint. That matters
when the named landmark is large: the geocoded point of a 500 m bridge can be far outside the
picture, and cameras that only look at it never see what the photo shows.
"""

from __future__ import annotations

from dataclasses import dataclass

from locator.domain.geo.frames import Geodetic


@dataclass(frozen=True, slots=True)
class ViewHints:
    heading_deg: float | None = None  # direction the camera faces, clockwise from north
    altitude_m: float | None = None  # camera height above the ground
    distance_m: float | None = None  # from the camera to the main subject
    landmarks: tuple[Geodetic, ...] = ()  # geocoded places seen in the picture, main subject first
    # Horizontal field of view: a zoomed-in shot of a skyline from kilometres away is far narrower
    # than a drone's ~75 degree lens, and renders at the wrong width do not match it.
    hfov_deg: float | None = None
