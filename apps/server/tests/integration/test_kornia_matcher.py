"""The kornia matcher adapters against an image pair whose true correspondence is known."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image, ImageDraw

from locator.i12e.matching.kornia.lightglue_matcher import LightGlueMatcher

pytestmark = pytest.mark.slow

SHIFT = np.array([14.0, 9.0])  # the reference is the photo moved this far right and down, in pixels


def _textured(seed: int = 3, size: tuple[int, int] = (640, 480)) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = Image.new("RGB", size, (90, 90, 90))
    draw = ImageDraw.Draw(img)
    for _ in range(260):
        x, y = rng.integers(0, size[0]), rng.integers(0, size[1])
        w, h = rng.integers(6, 60, size=2)
        colour = tuple(int(c) for c in rng.integers(0, 255, size=3))
        if rng.random() < 0.5:
            draw.rectangle((x, y, x + w, y + h), fill=colour)
        else:
            draw.ellipse((x, y, x + w, y + h), fill=colour)
    return np.asarray(img)


@pytest.fixture(scope="module")
def matcher() -> LightGlueMatcher:
    return LightGlueMatcher("aliked", device="cpu")


def test_lightglue_keeps_its_confident_matches_and_scores_them_high(matcher: LightGlueMatcher) -> None:
    photo = _textured()
    dx, dy = int(SHIFT[0]), int(SHIFT[1])
    reference = np.full_like(photo, 90)
    reference[dy:, dx:] = photo[:-dy, :-dx]

    m = matcher.match(photo, reference)

    assert len(m) >= 150  # a near-identical pair: hundreds of matches, not a handful
    correct = np.linalg.norm(m.reference_px - m.query_px - SHIFT, axis=1) < 2.0
    assert correct.mean() > 0.9
    # Scores are LightGlue's confidence: an easy pair scores high, and the best-ranked matches are right.
    assert np.median(m.scores) > 0.6
    best = np.argsort(-m.scores)[:20]
    assert correct[best].all()
