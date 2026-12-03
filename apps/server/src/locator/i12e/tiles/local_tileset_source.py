"""Tileset JSON and tile content from a folder on disk (synthetic city, recorded fixtures)."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

from locator.i12e.tiles.tileset_source import TilesetAccessError


class LocalTilesetSource:
    def __init__(self, tileset_json: Path) -> None:
        if not tileset_json.is_file():
            raise TilesetAccessError(f"tileset not found: {tileset_json}")
        self._root = tileset_json.resolve().as_uri()

    @property
    def root_uri(self) -> str:
        return self._root

    def resolve(self, base_uri: str, child: str) -> str:
        return urljoin(base_uri, child)

    def fetch(self, uri: str) -> bytes:
        path = Path(unquote(urlsplit(uri).path))
        try:
            return path.read_bytes()
        except OSError as exc:
            raise TilesetAccessError(f"cannot read tile {path.name}") from exc
