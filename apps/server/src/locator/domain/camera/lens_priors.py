"""Field-of-view priors for when a file lacks usable focal-length tags.

DJI camera model codes (EXIF ``Model``) map to 35 mm-equivalent focal lengths from
the manufacturers' spec sheets. Most consumer drones ship a ~24 mm-equivalent lens,
so that is the fallback; the solver refines focal length when matching anyway.
"""

from __future__ import annotations

from locator.domain.camera.intrinsics import Intrinsics

DEFAULT_FOCAL_35MM = 24.0

_MODEL_FOCAL_35MM: dict[str, float] = {
    "FC220": 26.0,  # Mavic Pro
    "FC2103": 24.0,  # Mavic Air
    "FC2204": 24.0,  # Mavic Mini
    "FC3170": 24.0,  # Mavic Air 2
    "FC3411": 22.0,  # Air 2S
    "FC3582": 24.0,  # Mini 3 Pro
    "FC8482": 24.0,  # Mini 4 Pro
    "FC7303": 24.0,  # Mini 2
    "FC6310": 24.0,  # Phantom 4 Pro
    "FC6310S": 24.0,
    "FC330": 20.0,  # Phantom 4
    "L1D-20C": 28.0,  # Mavic 2 Pro (Hasselblad)
    "FC2220": 24.0,  # Mavic 2 Zoom (wide end)
    "L2D-20C": 24.0,  # Mavic 3 Hasselblad
    "FC4170": 24.0,  # Mavic 3 Classic
    "FC4382": 24.0,  # Air 3 wide
    "FC3682": 24.0,  # Mini 4K / Mini 2 SE
}


def focal_35mm_for_model(model: str | None) -> float | None:
    if not model:
        return None
    key = model.strip().upper()
    return _MODEL_FOCAL_35MM.get(key)


def intrinsics_from_tags(
    width: int,
    height: int,
    *,
    focal_35mm: float | None = None,
    model: str | None = None,
    video: bool = False,
) -> tuple[Intrinsics, str]:
    """Best-effort intrinsics and a note on where they came from.

    For video, the spec 35 mm-equivalent describes the 4:3 photo mode; 16:9 video
    crops the sensor vertically, so the horizontal FOV is kept and applied to the frame.
    """
    focal = focal_35mm
    source = "35mm-equivalent focal length tag"
    if focal is None or focal <= 0:
        focal = focal_35mm_for_model(model)
        source = f"lens spec for camera model {model}"
    if focal is None:
        focal = DEFAULT_FOCAL_35MM
        source = "assumed 24 mm-equivalent lens (typical consumer drone)"
    if video and width / height > 1.5:
        photo = Intrinsics.from_35mm_equivalent(4000, 3000, focal)
        return Intrinsics.from_horizontal_fov(width, height, photo.hfov_deg), source + " (video crop)"
    return Intrinsics.from_35mm_equivalent(width, height, focal), source
