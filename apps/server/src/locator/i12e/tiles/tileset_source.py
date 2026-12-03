"""Where tileset JSON and tile content come from.

* ``HttpTilesetSource``: any HTTP tileset. For Google, child URIs are relative paths
  that carry a ``session`` parameter; the API key must be appended to every request
  and the session propagated to children that lack it.
* ``LocalTilesetSource``: a folder on disk (synthetic city, recorded fixtures).
* ``ion_endpoint``: resolves a Cesium ion asset to an HTTP source.
* ``SharedSession``: one source (one provider session) reused by every scene for a while.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit, urlunsplit

import httpx

from locator.core.errors import AppError

GOOGLE_ROOT = "https://tile.googleapis.com/v1/3dtiles/root.json"
ION_API = "https://api.cesium.com/v1/assets/{asset}/endpoint"
GOOGLE_ION_ASSET = 2275207
RETRYABLE = frozenset({400, 429, 500, 502, 503, 504})
RETRY_PAUSES_S = (0.5, 1.5, 3.0, 5.0)


class TilesetAccessError(AppError):
    code = "tiles_unavailable"


class TilesetSource(Protocol):
    @property
    def root_uri(self) -> str: ...

    def resolve(self, base_uri: str, child: str) -> str: ...

    def fetch(self, uri: str) -> bytes: ...


class HttpTilesetSource:
    def __init__(
        self,
        root_url: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        timeout_s: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._root = root_url
        self._params = params or {}
        self._client = client or httpx.Client(
            timeout=timeout_s,
            headers=headers,
            follow_redirects=True,
            limits=httpx.Limits(max_connections=32, max_keepalive_connections=32),
            http2=False,
        )

    @property
    def root_uri(self) -> str:
        return self._root

    def resolve(self, base_uri: str, child: str) -> str:
        url = urljoin(base_uri, child)
        base_q = dict(parse_qsl(urlsplit(base_uri).query))
        parts = urlsplit(url)
        q = dict(parse_qsl(parts.query))
        if "session" in base_q and "session" not in q:
            q["session"] = base_q["session"]
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(q), parts.fragment))

    def fetch(self, uri: str) -> bytes:
        parts = urlsplit(uri)
        q = dict(parse_qsl(parts.query))
        q.update({k: v for k, v in self._params.items() if k not in q})
        url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(q), parts.fragment))
        response: httpx.Response | None = None
        for attempt, pause in enumerate((0.0, *RETRY_PAUSES_S)):
            time.sleep(pause)
            try:
                response = self._client.get(url)
            except httpx.HTTPError as exc:
                if attempt == len(RETRY_PAUSES_S):
                    raise TilesetAccessError(f"tile request failed: {type(exc).__name__}") from exc
                continue
            # Google's tile API now and then answers a valid request with 400 or 5xx; a retry succeeds.
            if response.status_code not in RETRYABLE:
                break
        assert response is not None
        if response.status_code == 403:
            raise TilesetAccessError(
                "the 3D tiles provider refused access (403). Check the API key, that the Map Tiles API "
                "is enabled, and note that Google blocks Photorealistic 3D Tiles for EEA-billed projects"
            )
        if response.status_code == 429:
            raise TilesetAccessError("the 3D tiles provider is rate-limiting requests (429)")
        if response.status_code >= 400:
            raise TilesetAccessError(f"tile request failed with HTTP {response.status_code}")
        return response.content

    def close(self) -> None:
        self._client.close()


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


def google_source(api_key: str) -> HttpTilesetSource:
    if not api_key:
        raise TilesetAccessError("no Google Maps API key configured")
    return HttpTilesetSource(GOOGLE_ROOT, params={"key": api_key})


def ion_source(token: str, asset_id: int = GOOGLE_ION_ASSET) -> HttpTilesetSource:
    """Resolve a Cesium ion asset; ion may hand back an external (e.g. Google) URL."""
    if not token:
        raise TilesetAccessError("no Cesium ion token configured")
    try:
        r = httpx.get(ION_API.format(asset=asset_id), params={"access_token": token}, timeout=20.0)
    except httpx.HTTPError as exc:
        raise TilesetAccessError("Cesium ion is unreachable") from exc
    if r.status_code >= 400:
        raise TilesetAccessError(f"Cesium ion refused asset {asset_id} (HTTP {r.status_code})")
    info = r.json()
    if info.get("externalType") == "3DTILES":
        # e.g. Google via ion: the provider's key rides on the root URL and must reach every request
        url = str(info["options"]["url"])
        params = dict(parse_qsl(urlsplit(url).query))
        params.pop("session", None)
        return HttpTilesetSource(url, params=params)
    return HttpTilesetSource(str(info["url"]), headers={"Authorization": f"Bearer {info['accessToken']}"})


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
