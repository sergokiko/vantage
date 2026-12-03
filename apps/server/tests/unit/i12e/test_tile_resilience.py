"""A flaky tile server must not sink a whole job (seen with Google's 3D Tiles: sporadic HTTP 400)."""

from __future__ import annotations

import json

import httpx
import numpy as np
import pytest

from locator.domain.geo.frames import geodetic_to_ecef
from locator.i12e.tiles import http_tileset_source, shared_session
from locator.i12e.tiles.http_tileset_source import HttpTilesetSource
from locator.i12e.tiles.tileset_source import TilesetAccessError
from locator.i12e.tiles.tileset_traverser import LodPolicy, TilesetTraverser


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(http_tileset_source, "RETRY_PAUSES_S", (0.0, 0.0))


def _source(statuses: list[int]) -> tuple[HttpTilesetSource, list[str]]:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        status = statuses.pop(0) if statuses else 200
        return httpx.Response(status, content=b"tile" if status == 200 else b"{}")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return HttpTilesetSource("https://tiles.test/root.json", params={"key": "k"}, client=client), seen


def test_a_transient_error_is_retried() -> None:
    source, seen = _source([400, 503])
    assert source.fetch("https://tiles.test/a.glb") == b"tile"
    assert len(seen) == 3
    assert all("key=k" in url for url in seen)


def test_a_refusal_is_reported_at_once() -> None:
    source, seen = _source([403])
    with pytest.raises(TilesetAccessError, match="refused access"):
        source.fetch("https://tiles.test/a.glb")
    assert len(seen) == 1


def test_an_error_that_persists_is_reported() -> None:
    source, _ = _source([400, 400, 400])
    with pytest.raises(TilesetAccessError, match="HTTP 400"):
        source.fetch("https://tiles.test/a.glb")


class TwoBranches:
    """A root with two nested tilesets near the centre; one of them cannot be fetched."""

    def __init__(self) -> None:
        center = geodetic_to_ecef(48.2, 16.37, 0.0)
        sphere = [*center, 50.0]
        leaf = {"boundingVolume": {"sphere": sphere}, "geometricError": 0.0, "content": {"uri": "leaf.glb"}}
        self.docs = {
            "mem://root.json": {
                "root": {
                    "boundingVolume": {"sphere": sphere},
                    "geometricError": 100.0,
                    "children": [
                        {"boundingVolume": {"sphere": sphere}, "geometricError": 50.0, "content": {"uri": "good.json"}},
                        {"boundingVolume": {"sphere": sphere}, "geometricError": 50.0, "content": {"uri": "bad.json"}},
                    ],
                }
            },
            "mem://good.json": {"root": leaf},
        }

    @property
    def root_uri(self) -> str:
        return "mem://root.json"

    def resolve(self, base_uri: str, child: str) -> str:
        return f"mem://{child}"

    def fetch(self, uri: str) -> bytes:
        if uri not in self.docs:
            raise TilesetAccessError("tile request failed with HTTP 400")
        return json.dumps(self.docs[uri]).encode()


def test_a_nested_tileset_that_fails_costs_only_its_own_area() -> None:
    traverser = TilesetTraverser(TwoBranches())
    tiles = traverser.select(np.array(geodetic_to_ecef(48.2, 16.37, 0.0)), LodPolicy(radius_m=500.0))
    assert [t.uri for t in tiles] == ["mem://leaf.glb"]
    assert traverser.skipped == 1


class CountingSource:
    def __init__(self) -> None:
        self.fetches: list[str] = []

    @property
    def root_uri(self) -> str:
        return "mem://root.json"

    def resolve(self, base_uri: str, child: str) -> str:
        return child

    def fetch(self, uri: str) -> bytes:
        self.fetches.append(uri)
        return b"{}"


def test_scenes_share_one_provider_session_until_it_ages() -> None:
    made: list[CountingSource] = []
    now = [0.0]

    def factory() -> CountingSource:
        made.append(CountingSource())
        return made[-1]

    shared = shared_session.SharedSession(factory, ttl_s=60.0, clock=lambda: now[0])
    first, second = shared(), shared()
    assert first is second
    for source in (first, second):
        source.fetch("mem://root.json")
        source.fetch("mem://tile.glb")
    assert made[0].fetches == ["mem://root.json", "mem://tile.glb", "mem://tile.glb"]  # one root request
    assert not hasattr(first, "close")  # scenes must not close what the next one reuses
    now[0] = 61.0
    assert shared() is not first
    assert len(made) == 2
