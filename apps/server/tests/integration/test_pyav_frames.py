"""Frame extraction with PyAV, on a small video encoded here: the whole video, and only a chosen part."""

from __future__ import annotations

import itertools
from pathlib import Path

import av
import numpy as np
import pytest

from locator.i12e.video.pyav.pyav_frame_extractor import PyAvFrameExtractor

pytestmark = pytest.mark.slow

FPS, SECONDS = 10, 6


@pytest.fixture(scope="module")
def video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("video") / "flight.mp4"
    with av.open(str(path), "w") as out:
        stream = out.add_stream("mpeg4", rate=FPS)
        stream.width, stream.height, stream.pix_fmt = 64, 48, "yuv420p"
        stream.codec_context.gop_size = FPS  # a keyframe every second, as cameras write them
        for i in range(FPS * SECONDS):
            img = np.full((48, 64, 3), (i * 4) % 256, dtype=np.uint8)
            for packet in stream.encode(av.VideoFrame.from_ndarray(img, format="rgb24")):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    return path


def test_the_whole_video_is_sampled(video: Path, tmp_path: Path) -> None:
    frames = PyAvFrameExtractor()
    assert frames.probe(video).duration_s == pytest.approx(SECONDS, abs=0.15)
    got = frames.extract(video, tmp_path, every_s=1.0, max_frames=100, max_width=64)
    assert [round(f.t, 1) for f in got.frames] == [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]
    assert got.thumbnails[0].t == pytest.approx(0.0)
    assert all(f.path.is_file() for f in got.frames)


def test_only_the_chosen_part_is_sampled(video: Path, tmp_path: Path) -> None:
    got = PyAvFrameExtractor().extract(
        video, tmp_path, every_s=0.5, max_frames=100, max_width=64, start_s=2.3, end_s=4.2
    )
    assert [round(f.t, 1) for f in got.frames] == [2.3, 2.8, 3.3, 3.8]
    assert all(2.3 - 1e-6 <= t.t <= 4.2 + 1e-6 for t in got.thumbnails)
    assert got.thumbnails[0].t == pytest.approx(2.3)


def test_thumbnails_only(video: Path, tmp_path: Path) -> None:
    got = PyAvFrameExtractor().extract(video, tmp_path, every_s=6.0, max_frames=0, max_width=64)
    assert got.frames == ()
    times = [t.t for t in got.thumbnails]  # ~4 per second for finding cuts, at whole frames (10 fps: every 0.3 s)
    assert len(times) == 20
    assert min(b - a for a, b in itertools.pairwise(times)) >= 0.25 - 1e-6
