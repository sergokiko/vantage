"""Picks the most trustworthy altitude a file offers and expresses it on the ellipsoid.

Drone altitudes come in three flavours: above sea level (GNSS/barometric, often tens
of metres off), above the take-off point (barometric, usually good to a few metres),
and occasionally ellipsoidal. Google 3D Tiles live on the WGS84 ellipsoid, so
everything is converted there. When the 3D mesh tells us the ground height, the
take-off-relative altitude is preferred because it is the more reliable sensor.
"""

from __future__ import annotations

from dataclasses import dataclass

from locator.app.metadata.port.geoid import GeoidModel
from locator.domain.localization.result import AltitudeReport
from locator.domain.media.capture import AltitudeReference, ReportedAltitude

DISAGREEMENT_WARN_M = 25.0


@dataclass(frozen=True, slots=True)
class ResolvedAltitude:
    report: AltitudeReport
    method: str
    warnings: tuple[str, ...] = ()


def _pick(reported: tuple[ReportedAltitude, ...], reference: AltitudeReference) -> ReportedAltitude | None:
    return next((a for a in reported if a.reference is reference), None)


def resolve_altitude(
    reported: tuple[ReportedAltitude, ...],
    lat: float,
    lon: float,
    geoid: GeoidModel,
    *,
    ground_ellipsoid_m: float | None = None,
    takeoff_ground_ellipsoid_m: float | None = None,
) -> ResolvedAltitude | None:
    """``takeoff_ground_ellipsoid_m``: mesh height where the flight started (video), if known."""
    n = geoid.undulation(lat, lon)
    ellipsoid = _pick(reported, AltitudeReference.ELLIPSOID)
    msl = _pick(reported, AltitudeReference.MEAN_SEA_LEVEL)
    relative = _pick(reported, AltitudeReference.TAKEOFF)
    warnings: list[str] = []

    from_absolute: float | None = None
    if ellipsoid is not None:
        from_absolute = ellipsoid.value_m
    elif msl is not None:
        from_absolute = msl.value_m + n

    takeoff = takeoff_ground_ellipsoid_m if takeoff_ground_ellipsoid_m is not None else None
    from_relative = None if relative is None or takeoff is None else takeoff + relative.value_m

    if from_relative is not None:
        value, method = from_relative, "take-off height from the 3D mesh + relative altitude"
        if from_absolute is not None and abs(from_absolute - from_relative) > DISAGREEMENT_WARN_M:
            warnings.append(
                f"absolute and relative altitudes disagree by {abs(from_absolute - from_relative):.0f} m; "
                "using the relative one"
            )
    elif from_absolute is not None:
        value = from_absolute
        method = (
            "GNSS/barometric altitude, sea level → ellipsoid via EGM96" if ellipsoid is None else "ellipsoidal altitude"
        )
        if relative is not None and ground_ellipsoid_m is not None:
            implied_agl = value - ground_ellipsoid_m
            if abs(implied_agl - relative.value_m) > DISAGREEMENT_WARN_M:
                # Small drones' absolute altitude is GNSS-grade; checked on real photos against the
                # 3D tiles, it was 60-80 m off while ground + relative altitude matched the view.
                value = ground_ellipsoid_m + relative.value_m
                method = "ground below the drone + take-off-relative altitude (absolute altitude disagreed)"
                warnings.append(
                    f"the drone's absolute altitude puts it {implied_agl:.0f} m above the 3D ground, its "
                    f"take-off-relative altitude says {relative.value_m:.0f} m; using the relative one "
                    "(assumes it took off at about the height of the ground below it)"
                )
    elif relative is not None and ground_ellipsoid_m is not None:
        value = ground_ellipsoid_m + relative.value_m
        method = "ground below the drone + relative altitude (assumes take-off at the same ground height)"
        warnings.append("no absolute altitude in the file; assumed the drone took off from the ground below it")
    else:
        return None

    return ResolvedAltitude(
        AltitudeReport(ellipsoid_m=value, msl_m=value - n, ground_ellipsoid_m=ground_ellipsoid_m),
        method,
        tuple(warnings),
    )


def relative_only(
    reported: tuple[ReportedAltitude, ...], lat: float, lon: float, geoid: GeoidModel
) -> ResolvedAltitude | None:
    """A height above the take-off point and nothing else, placed as if the drone took off at sea level.

    A placeholder: the verify step replaces it with the 3D ground at take-off plus that height
    (older DJI flight logs, and photos that carry only a relative altitude).
    """
    relative = _pick(reported, AltitudeReference.TAKEOFF)
    if relative is None or any(a.reference is not AltitudeReference.TAKEOFF for a in reported):
        return None
    n = geoid.undulation(lat, lon)
    return ResolvedAltitude(
        AltitudeReport(ellipsoid_m=relative.value_m + n, msl_m=relative.value_m, ground_ellipsoid_m=None),
        "height above the take-off point only, until the 3D ground at take-off is known",
    )
