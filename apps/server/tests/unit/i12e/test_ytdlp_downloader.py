"""Downloading links: YouTube's JavaScript challenge needs a runtime, and yt-dlp only enables deno.

A server with Node.js 22+ (most developer machines) failed every YouTube link with "install deno".
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, ClassVar

import pytest

from locator.i12e.youtube.ytdlp import ytdlp_downloader
from locator.i12e.youtube.ytdlp.ytdlp_downloader import VideoDownloadError, YtDlpDownloader, js_runtimes


def _on_path(monkeypatch: pytest.MonkeyPatch, *found: str) -> None:
    monkeypatch.setattr(ytdlp_downloader.shutil, "which", lambda exe: f"/usr/local/bin/{exe}" if exe in found else None)


def test_every_runtime_on_the_machine_is_enabled_deno_first(monkeypatch: pytest.MonkeyPatch) -> None:
    _on_path(monkeypatch, "node")
    assert js_runtimes() == {"node": {"path": None}}
    _on_path(monkeypatch, "node", "deno", "qjs")
    assert list(js_runtimes()) == ["deno", "node", "quickjs"]
    _on_path(monkeypatch)
    assert js_runtimes() == {}


class FakeYoutubeDL:
    """Records the options each yt-dlp instance gets; the probe answers, the download fails."""

    seen: ClassVar[list[dict[str, Any]]] = []

    def __init__(self, params: dict[str, Any]) -> None:
        self.params = params
        FakeYoutubeDL.seen.append(params)

    def __enter__(self) -> FakeYoutubeDL:
        return self

    def __exit__(self, *exc: object) -> None:
        pass

    duration: ClassVar[float] = 60.0

    def extract_info(self, url: str, download: bool) -> dict[str, Any]:
        if download:
            for hook in self.params.get("progress_hooks", []):
                hook({"status": "downloading", "downloaded_bytes": 25, "total_bytes": 100})
                hook({"status": "finished"})
            raise RuntimeError("blocked")
        return {"title": "London from above", "duration": FakeYoutubeDL.duration}


def _download(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *, duration: float = 60.0, progress: list[float] | None = None
) -> VideoDownloadError:
    import yt_dlp

    FakeYoutubeDL.seen = []
    FakeYoutubeDL.duration = duration
    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYoutubeDL)
    with pytest.raises(VideoDownloadError) as caught:
        YtDlpDownloader().download(
            "https://www.youtube.com/watch?v=x", tmp_path, progress.append if progress is not None else None
        )
    return caught.value


def test_the_runtimes_found_are_passed_to_yt_dlp(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _on_path(monkeypatch, "node", "ffmpeg")
    error = _download(monkeypatch, tmp_path)
    assert all(p["js_runtimes"] == {"node": {"path": None}} for p in FakeYoutubeDL.seen)
    assert len(FakeYoutubeDL.seen) == 2  # the probe and the download
    assert "blocking downloaders" in error.message  # a runtime is there: the site said no


def test_yt_dlp_may_only_use_its_youtube_video_extractor(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _on_path(monkeypatch, "node", "ffmpeg")
    _download(monkeypatch, tmp_path)
    assert all(p["allowed_extractors"] == ["youtube"] for p in FakeYoutubeDL.seen)
    # yt-dlp matches the names whole and ignoring case: exactly one extractor, the single-video one.
    from yt_dlp.extractor import gen_extractor_classes

    names = [ie.IE_NAME for ie in gen_extractor_classes() if re.fullmatch("youtube", ie.IE_NAME, re.IGNORECASE)]
    assert names == ["youtube"]


def test_any_other_link_fails_without_a_request(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The real yt-dlp: the Generic extractor would fetch these (SSRF); with only YouTube's it finds no extractor."""
    import yt_dlp

    requests: list[object] = []

    def no_network(self: object, request: object) -> object:
        requests.append(request)
        raise AssertionError("no request may be made")

    monkeypatch.setattr(yt_dlp.YoutubeDL, "urlopen", no_network)
    for url in ("http://169.254.169.254/latest/meta-data/", "http://10.0.0.5/internal/report.mp4"):
        with pytest.raises(VideoDownloadError, match="could not be read"):
            YtDlpDownloader().download(url, tmp_path)
    assert requests == []

    # The control: with its default extractors, yt-dlp does request such a link.
    with yt_dlp.YoutubeDL({"quiet": True}) as ydl, pytest.raises(AssertionError):
        ydl.extract_info("http://10.0.0.5/internal/report.mp4", download=False)
    assert len(requests) == 1


def test_without_any_runtime_the_message_says_what_to_install(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _on_path(monkeypatch, "ffmpeg")
    error = _download(monkeypatch, tmp_path)
    assert "js_runtimes" not in FakeYoutubeDL.seen[0]
    assert "install Node.js 22 or later, or deno" in error.message


def test_a_video_up_to_20_minutes_is_downloaded_whole_with_progress(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The user picks one flight in the whole video. Cutting it (ffmpeg ranges) was slower and silent:
    a Hong Kong montage showed only its first 5 minutes in the trimmer, after 2 min 43 s without progress."""
    _on_path(monkeypatch, "node", "ffmpeg")
    progress: list[float] = []
    _download(monkeypatch, tmp_path, duration=19 * 60.0, progress=progress)
    assert "download_ranges" not in FakeYoutubeDL.seen[1]
    assert progress == [0.25, 1.0]


def test_a_longer_video_is_cut_to_its_first_20_minutes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _on_path(monkeypatch, "node", "ffmpeg")
    _download(monkeypatch, tmp_path, duration=95 * 60.0)
    assert "download_ranges" in FakeYoutubeDL.seen[1]


def test_never_more_than_1080p_even_for_vertical_videos_or_as_a_last_resort() -> None:
    parts = ytdlp_downloader.FORMAT.split("/")
    assert all("<=1080" in p for p in parts[:-1])
    assert any("width<=1080" in p for p in parts)  # a vertical 1080p video is 1920 high
    assert parts[-1] == "w"  # not "b", which may be the 4K original
