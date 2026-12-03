"""The error geocoders raise when their service is unreachable or refuses a query."""

from __future__ import annotations

from locator.core.errors import AppError


class GeocodingError(AppError):
    code = "geocoding_failed"
