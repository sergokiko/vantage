from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True, slots=True)
class Matches:
    """Corresponding pixels between a query photo and a reference render."""

    query_px: NDArray[np.float64]  # (N, 2)
    reference_px: NDArray[np.float64]  # (N, 2)
    scores: NDArray[np.float64]  # (N,) higher is better

    def __len__(self) -> int:
        return len(self.query_px)

    def subset(self, mask: NDArray[np.bool_]) -> Matches:
        return Matches(self.query_px[mask], self.reference_px[mask], self.scores[mask])

    @staticmethod
    def empty() -> Matches:
        z = np.zeros((0, 2))
        return Matches(z, z.copy(), np.zeros(0))


class FeatureMatcher(Protocol):
    def match(
        self,
        query: NDArray[np.uint8],
        reference: NDArray[np.uint8],
        reference_mask: NDArray[np.bool_] | None = None,
    ) -> Matches:
        """Matches between two RGB images; ``reference_mask`` marks pixels that may match (e.g. not sky)."""
        ...
