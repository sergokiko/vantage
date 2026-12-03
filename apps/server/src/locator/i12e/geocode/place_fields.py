"""Place fields the geocoders read alike: a radius from a bounding box, a label and detail from an address."""

from __future__ import annotations

from locator.domain.geo.frames import Geodetic, haversine_m


def radius_from_box(south: float, north: float, west: float, east: float) -> float:
    return max(30.0, haversine_m(Geodetic(south, west), Geodetic(north, east)) / 2.0)


def split_address(address: str, query: str) -> tuple[str, str]:
    """("Karlův most", "Prague 1, Czechia") from a full address; the query when there is none."""
    parts = [p.strip() for p in address.split(",") if p.strip()]
    if not parts:
        return query, ""
    rest = parts[1:]
    if len(rest) > 3:  # OpenStreetMap lists every district; the last few are what tell places apart
        rest = rest[-3:]
    return parts[0], ", ".join(rest)
