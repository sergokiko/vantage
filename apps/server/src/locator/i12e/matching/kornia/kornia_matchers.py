"""Feature matching with kornia: ALIKED or DISK keypoints + LightGlue, and LoFTR as a dense fallback.

Licences: LightGlue code/weights Apache-2.0, DISK Apache-2.0, ALIKED BSD-3. SuperPoint
is deliberately not used (non-commercial licence).

Device note: torch's MPS backend aborts the whole process on macOS 14 for some ops
LightGlue and ALIKED use, so the default device is CPU. Choose "mps" only on macOS 15+.
"""

from __future__ import annotations

import hashlib
import threading
from typing import Any

import kornia.feature as KF  # noqa: N812 - the library's own convention
import numpy as np
import torch
from numpy.typing import NDArray

from locator.app.fine.port.feature_matcher import Matches


def pick_device(name: str = "auto") -> torch.device:
    if name == "auto":
        return torch.device("cuda") if torch.cuda.is_available() else torch.device("cpu")
    return torch.device(name)


def _to_tensor(img: NDArray[np.uint8], device: torch.device) -> torch.Tensor:
    t = torch.from_numpy(np.require(img, requirements=["C", "W"])).to(device=device, dtype=torch.float32) / 255.0
    return t.permute(2, 0, 1)[None]


def _image_key(img: NDArray[np.uint8]) -> str:
    h = hashlib.blake2b(digest_size=16)
    h.update(str(img.shape).encode())
    h.update(np.ascontiguousarray(img[::7, ::7]).tobytes())
    return h.hexdigest()


class LightGlueMatcher:
    """Sparse keypoints + LightGlue. Caches the last few images' features (the query repeats)."""

    def __init__(
        self,
        features: str = "aliked",
        *,
        max_keypoints: int = 2048,
        device: str = "auto",
        min_score: float = 0.2,
        cache_size: int = 4,
    ) -> None:
        self._device = pick_device(device)
        self._features = features
        self._max_kp = max_keypoints
        self._min_score = min_score
        if features == "aliked":
            self._extractor: Any = KF.ALIKED.from_pretrained(
                "aliked-n16", max_num_keypoints=max_keypoints, device=self._device
            ).eval()
        elif features == "disk":
            self._extractor = KF.DISK.from_pretrained("depth", device=self._device).eval()
        else:
            raise ValueError(f"unknown feature type {features}")
        self._matcher = KF.LightGlueMatcher(features).to(self._device).eval()
        self._cache: dict[str, tuple[torch.Tensor, torch.Tensor]] = {}
        self._cache_order: list[str] = []
        self._cache_size = cache_size
        self._lock = threading.Lock()  # torch modules are not re-entrant across threads

    def _extract(self, img: NDArray[np.uint8]) -> tuple[torch.Tensor, torch.Tensor]:
        key = _image_key(img)
        if key in self._cache:
            return self._cache[key]
        tensor = _to_tensor(img, self._device)
        if self._features == "disk":
            feats = self._extractor(tensor, n=self._max_kp, pad_if_not_divisible=True)[0]
        else:
            feats = self._extractor(tensor)[0]
        result = (feats.keypoints, feats.descriptors)
        self._cache[key] = result
        self._cache_order.append(key)
        if len(self._cache_order) > self._cache_size:
            self._cache.pop(self._cache_order.pop(0), None)
        return result

    def match(
        self,
        query: NDArray[np.uint8],
        reference: NDArray[np.uint8],
        reference_mask: NDArray[np.bool_] | None = None,
    ) -> Matches:
        with self._lock, torch.inference_mode():
            kp_q, desc_q = self._extract(query)
            kp_r, desc_r = self._extract(reference)
            if reference_mask is not None and len(kp_r):
                xy = kp_r.round().long().cpu().numpy()
                xy[:, 0] = xy[:, 0].clip(0, reference_mask.shape[1] - 1)
                xy[:, 1] = xy[:, 1].clip(0, reference_mask.shape[0] - 1)
                keep = torch.from_numpy(reference_mask[xy[:, 1], xy[:, 0]]).to(self._device)
                kp_r, desc_r = kp_r[keep], desc_r[keep]
            if len(kp_q) < 8 or len(kp_r) < 8:
                return Matches.empty()
            lafs_q = KF.laf_from_center_scale_ori(kp_q[None], torch.ones(1, len(kp_q), 1, 1, device=self._device))
            lafs_r = KF.laf_from_center_scale_ori(kp_r[None], torch.ones(1, len(kp_r), 1, 1, device=self._device))
            # kornia's LightGlueMatcher returns LightGlue's match confidence (higher is better), not a distance.
            conf, idx = self._matcher(desc_q, desc_r, lafs_q, lafs_r, hw1=query.shape[:2], hw2=reference.shape[:2])
            if len(idx) == 0:
                return Matches.empty()
            scores = conf.reshape(-1).clamp(0, 1)
            keep_m = scores >= self._min_score
            idx = idx[keep_m]
            q = kp_q[idx[:, 0]].cpu().numpy().astype(np.float64)
            r = kp_r[idx[:, 1]].cpu().numpy().astype(np.float64)
            return Matches(q, r, scores[keep_m].cpu().numpy().astype(np.float64))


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
