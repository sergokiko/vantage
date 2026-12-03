"""The part of a video to locate: one drone flight.

Videos on YouTube, and many straight from a phone, are edited montages: several flights
filmed in different places, cut together. The task is one flight, so the user chooses the
part to locate (an upload before it is sent, a link once it has been downloaded). Everything
after that - frames, cuts, place recognition, telemetry - only looks inside the clip.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

from locator.core.errors import InvalidInputError

MIN_CLIP_S = 2.0  # a few sampled frames at least


@dataclass(frozen=True, slots=True)
class Clip:
    start_s: float = 0.0
    end_s: float | None = None  # None: to the end of the video

    def __post_init__(self) -> None:
        if not math.isfinite(self.start_s) or self.start_s < 0.0:
            raise InvalidInputError("a clip cannot start before the video does")
        if self.end_s is not None and (not math.isfinite(self.end_s) or self.end_s - self.start_s < MIN_CLIP_S):
            raise InvalidInputError(f"the chosen part must be at least {MIN_CLIP_S:.0f} s long")

    @property
    def is_whole(self) -> bool:
        return self.start_s == 0.0 and self.end_s is None

    def end_within(self, duration_s: float) -> float:
        """Where the clip ends in a video this long."""
        return duration_s if self.end_s is None else min(self.end_s, duration_s)

    def fits(self, duration_s: float) -> bool:
        """Whether at least ``MIN_CLIP_S`` of the clip lies inside a video this long."""
        return duration_s <= 0.0 or self.end_within(duration_s) - self.start_s >= MIN_CLIP_S - 1e-6

    def contains(self, t: float) -> bool:
        return t >= self.start_s - 1e-6 and (self.end_s is None or t <= self.end_s + 1e-6)


# A take is offered as a part to locate, so it is never shorter than one: a 1.5 s shot of a fast-cut
# montage was refused when picked, and a short last take failed the job.
MIN_TAKE_S = MIN_CLIP_S


def takes_between(cuts: list[float], duration_s: float) -> tuple[tuple[float, float], ...]:
    """Continuous takes (start, end) of a video, given the start time of every take after the first.

    A take shorter than ``MIN_TAKE_S`` joins the next one (the last joins the one before): a YouTube
    video's 0.3 s fade-in was offered as "Take 1 · 0:00–0:00".
    """
    kept = [0.0]
    for cut in sorted(c for c in cuts if 0.0 < c < duration_s):
        if cut - kept[-1] >= MIN_TAKE_S:
            kept.append(cut)
    if len(kept) > 1 and duration_s - kept[-1] < MIN_TAKE_S:
        kept.pop()
    edges = [*kept, duration_s]
    return tuple((a, b) for a, b in itertools.pairwise(edges) if b > a)
