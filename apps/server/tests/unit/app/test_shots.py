import numpy as np

from locator.app.video.port.frame_extractor import Thumbnail
from locator.app.video.shots import change_scores, cut_times, shot_ids


def _scene(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    base = rng.integers(0, 255, (9, 16, 3), dtype=np.uint8)
    return np.kron(base, np.ones((6, 6, 1), dtype=np.uint8))  # blocky 96x54 "landscape"


def _take(seed: int, n: int, drift: int = 1) -> list[np.ndarray]:
    """A continuous take: the view drifts a little between thumbnails."""
    a = _scene(seed)
    return [np.roll(a, i * drift, axis=1) for i in range(n)]


def _thumbs(images: list[np.ndarray], every: float = 0.25) -> list[Thumbnail]:
    return [Thumbnail(i * every, img) for i, img in enumerate(images)]


def test_motion_inside_a_take_scores_low_and_a_cut_high() -> None:
    a = _scene(1)
    panned = np.roll(a, 2, axis=1)
    brighter = np.clip(panned.astype(int) + 4, 0, 255).astype(np.uint8)  # exposure drifting
    scores = change_scores([a, panned, brighter, _scene(2)])
    assert max(scores[:2]) < 0.12 < scores[2]


def test_cuts_are_found_between_takes() -> None:
    images = _take(1, 20) + _take(2, 12) + _take(3, 16)
    assert cut_times(_thumbs(images)) == [5.0, 8.0]


def test_a_fast_take_is_not_cut_up() -> None:
    """Large but steady motion: every step is a big change, none stands out from its neighbours."""
    assert cut_times(_thumbs(_take(4, 40, drift=6))) == []


def test_two_cuts_in_quick_succession_count_once() -> None:
    images = _take(1, 20) + _take(2, 2) + _take(3, 20)  # a half-second flash between takes
    assert len(cut_times(_thumbs(images))) == 1


def test_shot_ids_count_the_cuts_before_each_time() -> None:
    assert shot_ids([0.0, 2.4, 2.5, 7.0, 9.9], [2.5, 9.0]) == [0, 0, 1, 1, 2]
    assert shot_ids([1.0, 2.0], []) == [0, 0]
