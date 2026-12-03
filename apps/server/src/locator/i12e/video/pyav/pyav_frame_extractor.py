"""Video probing and frame extraction with PyAV (FFmpeg bindings)."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from typing import Any

import av
import numpy as np
from PIL import Image

from locator.app.video.port.frame_extractor import Extraction, Thumbnail, VideoFrame, VideoInfo
from locator.core.errors import InvalidInputError

THUMB_WIDTH = 96


class PyAvFrameExtractor:
    def probe(self, path: Path) -> VideoInfo:
        try:
            with av.open(str(path)) as container:
                stream = container.streams.video[0]
                duration = (
                    float(stream.duration * stream.time_base)
                    if stream.duration and stream.time_base
                    else float(container.duration or 0) / av.time_base
                )
                fps = float(stream.average_rate or stream.guessed_rate or 30)
                return VideoInfo(duration, stream.codec_context.width, stream.codec_context.height, fps)
        except (av.error.FFmpegError, IndexError) as exc:
            raise InvalidInputError(f"cannot read video {path.name}") from exc

    def extract(
        self,
        path: Path,
        out_dir: Path,
        *,
        every_s: float,
        max_frames: int,
        max_width: int,
        thumb_every_s: float = 0.25,
        start_s: float = 0.0,
        end_s: float | None = None,
    ) -> Extraction:
        """One pass over the video (or the part asked for): decoding is sequential anyway, so the
        dense thumbnails are nearly free (a 5-minute 1080p video takes ~12 s on an M1 Pro)."""
        info = self.probe(path)
        end = info.duration_s if end_s is None or info.duration_s <= 0 else min(end_s, info.duration_s)
        span = end - start_s if end > start_s else info.duration_s
        step = max(every_s, span / max(1, max_frames)) if span > 0 else every_s
        out_dir.mkdir(parents=True, exist_ok=True)
        thumb_w = THUMB_WIDTH
        thumb_h = max(8, round(THUMB_WIDTH * info.height / info.width)) if info.width else THUMB_WIDTH * 9 // 16
        frames: list[VideoFrame] = []
        thumbs: list[Thumbnail] = []
        next_t = next_thumb = start_s
        with av.open(str(path)) as container:
            stream = container.streams.video[0]
            stream.thread_type = "AUTO"
            if start_s > 0 and stream.time_base:  # land on the keyframe before the start, decode from there
                container.seek(int(start_s / stream.time_base), stream=stream, any_frame=False, backward=True)
            for frame in container.decode(stream):
                t = _seconds(frame, stream)
                if t + 1e-6 < start_s:
                    continue
                if end_s is not None and t > end_s + 1e-6:
                    break
                if t + 1e-6 >= next_thumb:
                    small = frame.to_ndarray(width=thumb_w, height=thumb_h, format="rgb24")
                    thumbs.append(Thumbnail(t, np.asarray(small, dtype=np.uint8)))
                    next_thumb = t + thumb_every_s
                if t + 1e-6 >= next_t and len(frames) < max_frames:
                    target = out_dir / f"frame_{len(frames):05d}.jpg"
                    _save(frame, target, max_width)
                    frames.append(VideoFrame(t, target))
                    next_t = t + step
        return Extraction(tuple(frames), tuple(thumbs))

    def frame_at(self, path: Path, t: float, out_path: Path, *, max_width: int) -> VideoFrame:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with av.open(str(path)) as container:
            stream = container.streams.video[0]
            if stream.time_base:
                container.seek(int(t / stream.time_base), stream=stream, any_frame=False, backward=True)
            last: Any = None
            for frame in container.decode(stream):
                last = frame
                if _seconds(frame, stream) >= t:
                    break
            if last is None:
                raise InvalidInputError(f"no frame at {t:.1f}s in {path.name}")
            _save(last, out_path, max_width)
            return VideoFrame(_seconds(last, stream), out_path)


def _seconds(frame: Any, stream: Any) -> float:
    if frame.pts is None:
        return float(frame.time or 0.0)
    return float(frame.pts * (stream.time_base or Fraction(1, 1000)))


def _save(frame: Any, target: Path, max_width: int) -> None:
    img: Image.Image = frame.to_image()
    if img.width > max_width:
        img = img.resize((max_width, round(img.height * max_width / img.width)), Image.Resampling.LANCZOS)
    img.save(target, quality=92)
