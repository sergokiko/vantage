from typing import Protocol


class GeoidModel(Protocol):
    """Geoid undulation N: ellipsoid height = sea-level (orthometric) height + N."""

    def undulation(self, lat: float, lon: float) -> float: ...
