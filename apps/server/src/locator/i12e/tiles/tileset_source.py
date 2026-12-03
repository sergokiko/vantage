"""Where tileset JSON and tile content come from."""

from __future__ import annotations

from typing import Protocol

from locator.core.errors import AppError


class TilesetAccessError(AppError):
    code = "tiles_unavailable"


class TilesetSource(Protocol):
    @property
    def root_uri(self) -> str: ...

    def resolve(self, base_uri: str, child: str) -> str: ...

    def fetch(self, uri: str) -> bytes: ...
