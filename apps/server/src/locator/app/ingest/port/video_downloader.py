from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True, slots=True)
class DownloadedVideo:
    path: Path
    title: str = ""
    description: str = ""
    tags: tuple[str, ...] = ()
    location: str | None = None
    uploader: str | None = None
    duration_s: float = 0.0
    truncated_to_s: float | None = None  # long videos are cut to their first minutes


class VideoDownloader(Protocol):
    def download(
        self, url: str, dest_dir: Path, on_progress: Callable[[float], None] | None = None
    ) -> DownloadedVideo: ...
