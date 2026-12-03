"""Feature matching with kornia: LoFTR as a dense fallback."""

from __future__ import annotations

import threading

import kornia.feature as KF  # noqa: N812 - the library's own convention
import numpy as np
import torch
from numpy.typing import NDArray

from locator.app.fine.port.feature_matcher import Matches
from locator.i12e.matching.kornia.torch_device import pick_device


class LoftrMatcher:
    """Dense, detector-free matching; slower but more robust across the photo/mesh domain gap."""

    def __init__(self, *, device: str = "auto", max_side: int = 640, min_confidence: float = 0.4) -> None:
        self._device = pick_device(device)
        self._model = KF.LoFTR(pretrained="outdoor").to(self._device).eval()
        self._max_side = max_side
        self._min_conf = min_confidence
        self._lock = threading.Lock()

    def _prepare(self, img: NDArray[np.uint8]) -> tuple[torch.Tensor, float]:
        h, w = img.shape[:2]
        scale = min(1.0, self._max_side / max(h, w))
        nh, nw = int(round(h * scale / 8) * 8), int(round(w * scale / 8) * 8)
        gray = img.astype(np.float32).mean(axis=2) / 255.0
        t = torch.from_numpy(gray)[None, None].to(self._device)
        t = torch.nn.functional.interpolate(t, size=(nh, nw), mode="area")
        return t, w / nw

    def match(
        self,
        query: NDArray[np.uint8],
        reference: NDArray[np.uint8],
        reference_mask: NDArray[np.bool_] | None = None,
    ) -> Matches:
        tq, sq = self._prepare(query)
        tr, sr = self._prepare(reference)
        with self._lock, torch.inference_mode():
            out = self._model({"image0": tq, "image1": tr})
        conf = out["confidence"].cpu().numpy().astype(np.float64)
        q = out["keypoints0"].cpu().numpy().astype(np.float64) * sq
        r = out["keypoints1"].cpu().numpy().astype(np.float64) * sr
        keep = conf >= self._min_conf
        if reference_mask is not None and len(r):
            cols = np.clip(r[:, 0].astype(int), 0, reference_mask.shape[1] - 1)
            rows = np.clip(r[:, 1].astype(int), 0, reference_mask.shape[0] - 1)
            keep &= reference_mask[rows, cols]
        return Matches(q[keep], r[keep], conf[keep])
