"""Well-spread, high-scoring partial matches offered as point pairs the user can confirm."""

from __future__ import annotations

import numpy as np

from locator.app.fine.localize_image_service import Correspondences
from locator.domain.geo.frames import Geodetic
from locator.domain.job.input_request import PointPairSuggestion


def pair_suggestions(corr: Correspondences, width: int, height: int, n: int = 8) -> tuple[PointPairSuggestion, ...]:
    """Well-spread, high-scoring partial matches the user can confirm instead of clicking."""
    if len(corr) == 0:
        return ()
    order = np.argsort(-corr.scores)
    picked: list[int] = []
    min_gap = 0.12 * max(width, height)
    for i in order:
        if all(np.linalg.norm(corr.query_px[i] - corr.query_px[j]) > min_gap for j in picked):
            picked.append(int(i))
        if len(picked) == n:
            break
    return tuple(
        PointPairSuggestion(
            (float(corr.query_px[i, 0]), float(corr.query_px[i, 1])),
            Geodetic.from_ecef(corr.world_ecef[i]),
            float(corr.scores[i]),
        )
        for i in picked
    )
