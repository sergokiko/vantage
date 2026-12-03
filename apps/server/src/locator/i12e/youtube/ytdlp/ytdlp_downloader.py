"""Downloads YouTube videos with yt-dlp, which may use its YouTube extractor and nothing else.

Downloading from YouTube is against its Terms of Service; the project does it
knowingly (see docs/DATA_SOURCES_AND_PRIVACY.md). YouTube actively blocks downloaders,
so failures are expected and reported with a clear "upload the file instead" message.

Metadata (title, description, tags, duration) is read first. A video up to ``max_seconds``
(20 minutes by default) is downloaded whole by yt-dlp's own downloader, which is fast and
reports its progress; the user then picks one flight in it. A longer one is cut to its start
during download (ffmpeg ranges, slower and without progress) so a 4-hour stream never lands on
disk. Quality is at most 1080p on the short side: the analysis uses frames 1280 px wide.

YouTube now hides its video formats behind a JavaScript challenge. yt-dlp solves it with
yt-dlp-ejs (a dependency) run by a JavaScript runtime, and enables only deno by default.
Every runtime found on the machine is enabled, deno first as yt-dlp recommends, so a server
with Node.js 22+ (most developer machines) needs nothing extra.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from locator.app.ingest.port.video_downloader import DownloadedVideo
from locator.core.errors import AppError

MAX_BYTES = 2 * 1024**3
# Only YouTube's single-video extractor (names are matched whole). Without this, yt-dlp's Generic
# extractor fetches any URL it is given, internal addresses included; a redirect to another
# extractor (a url result) fails too, as yt-dlp only follows it to extractors it loaded.
ALLOWED_EXTRACTORS = ["youtube"]
# (yt-dlp's name, executable), in yt-dlp's order of preference; Node.js must be 22 or later
JS_RUNTIMES = (("deno", "deno"), ("node", "node"), ("bun", "bun"), ("quickjs", "qjs"))
# At most 1080p, also for vertical videos (1080 wide), mp4 first; never the original 4K, even as a
# last resort ("w": the smallest there is).
FORMAT = "/".join(
    [
        "bv*[height<=1080][ext=mp4]",
        "bv*[width<=1080][ext=mp4]",
        "b[height<=1080][ext=mp4]",
        "bv*[height<=1080]",
        "bv*[width<=1080]",
        "b[height<=1080]",
        "b[width<=1080]",
        "w",
    ]
)


class VideoDownloadError(AppError):
    code = "video_download_failed"


class YtDlpDownloader:
    def __init__(self, *, max_seconds: float = 1200.0) -> None:
        self._max_seconds = max_seconds
        # Before any yt-dlp use: it caches whether ffmpeg works the first time it looks.
        self._ffmpeg = _ffmpeg()

    def download(self, url: str, dest_dir: Path, on_progress: Callable[[float], None] | None = None) -> DownloadedVideo:
        try:
            import yt_dlp
            from yt_dlp.utils import download_range_func
        except ImportError as exc:
            raise VideoDownloadError("yt-dlp is not installed on this server") from exc

        def hook(status: dict[str, Any]) -> None:
            if on_progress is None:
                return
            if status.get("status") == "finished":
                on_progress(1.0)
                return
            if status.get("status") != "downloading":
                return
            total = status.get("total_bytes") or status.get("total_bytes_estimate")
            if total:
                on_progress(min(1.0, float(status.get("downloaded_bytes", 0)) / float(total)))

        base: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "noplaylist": True,
            "allowed_extractors": ALLOWED_EXTRACTORS,
        }
        if self._ffmpeg is not None:
            base["ffmpeg_location"] = self._ffmpeg
        runtimes = js_runtimes()
        if runtimes:
            base["js_runtimes"] = runtimes
        try:
            with yt_dlp.YoutubeDL({**base, "skip_download": True}) as probe:
                info = probe.extract_info(url, download=False)
        except Exception as exc:  # yt-dlp raises many types; all mean "could not read the link"
            raise VideoDownloadError(f"the link could not be read; {self._hint()}") from exc
        if info is None or info.get("_type") == "playlist":
            raise VideoDownloadError("that link is not a single video")
        if info.get("is_live"):
            raise VideoDownloadError("live streams are not supported; use a recorded video")

        options: dict[str, Any] = {
            **base,
            "format": FORMAT,
            "outtmpl": str(dest_dir / "source.%(ext)s"),
            "max_filesize": MAX_BYTES,
            "progress_hooks": [hook],
            "retries": 3,
        }
        duration = float(info.get("duration") or 0.0)
        if duration > self._max_seconds:
            options["download_ranges"] = download_range_func([], [(0.0, self._max_seconds)])
            options["force_keyframes_at_cuts"] = False
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                done = ydl.extract_info(url, download=True)
                path = Path(ydl.prepare_filename(done))
        except Exception as exc:
            raise VideoDownloadError(f"the video could not be downloaded; {self._hint()}") from exc
        if not path.is_file():
            candidates = sorted(dest_dir.glob("source.*"))
            if not candidates:
                raise VideoDownloadError("the download finished but no video file was produced")
            path = candidates[0]
        return DownloadedVideo(
            path=path,
            title=str(info.get("title") or ""),
            description=str(info.get("description") or ""),
            tags=tuple(str(t) for t in info.get("tags") or ()),
            location=info.get("location"),
            uploader=info.get("uploader"),
            duration_s=duration,
            truncated_to_s=self._max_seconds if duration > self._max_seconds else None,
        )

    @staticmethod
    def _hint() -> str:
        if not js_runtimes():
            return (
                "YouTube now needs a JavaScript runtime for downloads - install Node.js 22 or later, or deno, "
                "on the server (or upload the file instead)"
            )
        return "the site may be blocking downloaders - please upload the file instead"


def js_runtimes() -> dict[str, dict[str, str | None]]:
    """The JavaScript runtimes on this machine, as yt-dlp's ``js_runtimes`` option (preferred first)."""
    return {name: {"path": None} for name, exe in JS_RUNTIMES if shutil.which(exe)}


def _ffmpeg() -> str | None:
    """The bundled ffmpeg (imageio-ffmpeg), linked as ``ffmpeg`` - yt-dlp recognises it by name.

    yt-dlp's partial-download check ignores ``ffmpeg_location`` and only searches PATH (a known
    FIXME upstream), so the link's folder is also put first on this process's PATH.
    """
    try:
        import imageio_ffmpeg

        exe = Path(imageio_ffmpeg.get_ffmpeg_exe())
    except (ImportError, RuntimeError):
        return shutil.which("ffmpeg")
    bin_dir = Path(tempfile.gettempdir()) / "drone-locator-bin"
    link = bin_dir / "ffmpeg"
    bin_dir.mkdir(parents=True, exist_ok=True)
    if not link.exists():
        link.symlink_to(exe)
    path = os.environ.get("PATH", "")
    if not path.startswith(str(bin_dir)):
        os.environ["PATH"] = f"{bin_dir}{os.pathsep}{path}"
    return str(link)
