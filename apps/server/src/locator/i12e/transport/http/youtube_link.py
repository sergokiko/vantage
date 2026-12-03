"""Which links the server fetches: one YouTube video, nothing else.

A link job runs a downloader on the server. Taking any URL would let anyone who can reach the API
make the server request internal addresses (cloud metadata, the LAN) and serve back what it got.
So a link must name one YouTube video, and the downloader is only ever handed the canonical
``https://www.youtube.com/watch?v=<id>`` rebuilt from the video id: the host, port, credentials,
path and query the user sent never reach it.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

_VIDEO_ID = re.compile(r"[0-9A-Za-z_-]{11}")
_WATCH_HOSTS = frozenset({"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"})
_EMBED_HOSTS = frozenset({"youtube-nocookie.com", "www.youtube-nocookie.com"})
_ID_PATHS = frozenset({"shorts", "live", "embed", "v"})  # youtube.com/shorts/<id> and the like


def youtube_video_url(link: str) -> str | None:
    """The canonical watch URL of the YouTube video ``link`` points to; None if it points to anything else."""
    try:
        parts = urlsplit(link.strip())
        port = parts.port
    except ValueError:  # a port that is not a number, a malformed IPv6 host
        return None
    if parts.scheme not in ("http", "https") or parts.username is not None or port not in (None, 80, 443):
        return None
    host = (parts.hostname or "").rstrip(".")
    segments = [s for s in parts.path.split("/") if s]
    video_id: str | None = None
    if host == "youtu.be" and len(segments) == 1:
        video_id = segments[0]
    elif host in _WATCH_HOSTS and segments == ["watch"]:
        ids = parse_qs(parts.query).get("v", [])  # a playlist's `list=` is dropped
        video_id = ids[0] if ids else None
    elif host in _WATCH_HOSTS | _EMBED_HOSTS and len(segments) == 2 and segments[0] in _ID_PATHS:
        video_id = segments[1]
    if video_id is None or not _VIDEO_ID.fullmatch(video_id):
        return None
    return f"https://www.youtube.com/watch?v={video_id}"
