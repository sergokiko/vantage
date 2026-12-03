"""Fetches a video from a link and turns its title/description into location clues."""

from __future__ import annotations

import re
from dataclasses import dataclass

from locator.app.ingest.port.video_downloader import VideoDownloader
from locator.app.jobs.port.media_store import MediaStore
from locator.core.cancellation import CancelToken
from locator.core.progress import Progress
from locator.domain.job.job import MediaRef
from locator.domain.media.capture import MediaKind

PROGRESS_STEP = 0.02  # report the download every 2%
_URL = re.compile(r"https?://\S+")
_HASHTAG = re.compile(r"#(\w+)")


@dataclass(frozen=True, slots=True)
class IngestResult:
    media: MediaRef
    text_clues: tuple[str, ...]


def text_clues(title: str, description: str, tags: tuple[str, ...], location: str | None) -> tuple[str, ...]:
    """Short place-like strings worth geocoding, most specific first."""
    clues: list[str] = []
    if location:
        clues.append(location)
    if title:
        clues.append(_HASHTAG.sub(r"\1", _URL.sub("", title)).strip(" -|·"))
    first_line = next(
        (ln.strip() for ln in description.splitlines() if ln.strip() and not _URL.fullmatch(ln.strip())), ""
    )
    if first_line:
        clues.append(_URL.sub("", first_line)[:160])
    clues.extend(t for t in tags[:5] if len(t) > 2)
    return tuple(dict.fromkeys(c for c in clues if c))


class IngestYoutubeService:
    def __init__(self, downloader: VideoDownloader, media: MediaStore) -> None:
        self._downloader = downloader
        self._media = media

    def execute(self, job_id: str, url: str, progress: Progress, cancel: CancelToken) -> IngestResult:
        progress("downloading the video")
        reported = [0.0]

        def on_progress(fraction: float) -> None:
            cancel.raise_if_cancelled()
            # yt-dlp reports many times a second; each report is saved and pushed to the browser.
            if fraction - reported[0] >= PROGRESS_STEP or (fraction >= 1.0 > reported[0]):
                reported[0] = fraction
                progress(f"downloading the video: {fraction:.0%}", fraction=fraction)

        video = self._downloader.download(url, self._media.work_dir(job_id), on_progress)
        stored = self._media.adopt_file(video.path, video.path.name, "video/mp4")
        clues = text_clues(video.title, video.description, video.tags, video.location)
        evidence: dict[str, object] = {"title": video.title[:120], "clues": list(clues[:4])}
        if video.truncated_to_s is not None:
            evidence["used_first_s"] = round(video.truncated_to_s)
        progress("video downloaded", evidence=evidence)
        return IngestResult(MediaRef(stored.media_id, MediaKind.VIDEO, stored.filename), clues)
