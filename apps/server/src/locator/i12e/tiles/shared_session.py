"""One source (one provider session) reused by every scene for a while."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from locator.i12e.tiles.tileset_source import TilesetSource


class _RootOnce:
    """Delegates to a source but fetches its root document only once (it carries the session)."""

    def __init__(self, source: TilesetSource) -> None:
        self._source = source
        self._root: bytes | None = None
        self._lock = threading.Lock()

    @property
    def root_uri(self) -> str:
        return self._source.root_uri

    def resolve(self, base_uri: str, child: str) -> str:
        return self._source.resolve(base_uri, child)

    def fetch(self, uri: str) -> bytes:
        if uri != self._source.root_uri:
            return self._source.fetch(uri)
        with self._lock:
            if self._root is None:
                self._root = self._source.fetch(uri)
            return self._root


class SharedSession:
    """A source factory that hands out the same source for ``ttl_s``.

    Google's 3D Tiles allow only a few root requests per minute (HTTP 429 "3D Tiles root requests
    per minute"), and one job opens several scenes: the search area, ground probes, verification,
    one per video take. Reusing the provider session, and the root document that starts it, keeps
    that to one root request per ``ttl_s`` per server. The shared source has no ``close``: scenes
    leave it open for the next one.
    """

    def __init__(
        self, factory: Callable[[], TilesetSource], ttl_s: float = 1800.0, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._factory = factory
        self._ttl = ttl_s
        self._clock = clock
        self._lock = threading.Lock()
        self._source: TilesetSource | None = None
        self._born = 0.0

    def __call__(self) -> TilesetSource:
        with self._lock:
            if self._source is None or self._clock() - self._born > self._ttl:
                self._source = _RootOnce(self._factory())
                self._born = self._clock()
            return self._source
