"""Tileset JSON and tile content over HTTP.

* ``HttpTilesetSource``: any HTTP tileset. For Google, child URIs are relative paths
  that carry a ``session`` parameter; the API key must be appended to every request
  and the session propagated to children that lack it.
* ``ion_source``: resolves a Cesium ion asset to an HTTP source.
"""

from __future__ import annotations

import time
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import httpx

from locator.i12e.tiles.tileset_source import TilesetAccessError

GOOGLE_ROOT = "https://tile.googleapis.com/v1/3dtiles/root.json"
ION_API = "https://api.cesium.com/v1/assets/{asset}/endpoint"
GOOGLE_ION_ASSET = 2275207
RETRYABLE = frozenset({400, 429, 500, 502, 503, 504})
RETRY_PAUSES_S = (0.5, 1.5, 3.0, 5.0)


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
