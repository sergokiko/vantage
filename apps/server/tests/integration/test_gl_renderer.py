import numpy as np
import pytest

from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import EnuFrame, Geodetic
from locator.i12e.render.moderngl.gl_scene_renderer import GlSceneRenderer, SceneMesh

pytestmark = pytest.mark.slow

FRAME = EnuFrame(Geodetic(48.2, 16.37, 180.0))


def _checker(n: int = 256, cells: int = 16) -> np.ndarray:
    yy, xx = np.mgrid[0:n, 0:n] // (n // cells)
    board = ((xx + yy) % 2 * 180 + 40).astype(np.uint8)
    return np.dstack([board, board // 2 + 60, 255 - board])


def _ground(size: float = 400.0) -> SceneMesh:
    s = size / 2
    pos = np.array([[-s, -s, 0], [s, -s, 0], [s, s, 0], [-s, s, 0]], dtype=np.float32)
    uv = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float32)
    return SceneMesh(pos, uv, np.array([[0, 1, 2], [0, 2, 3]], dtype=np.uint32), _checker())


def _box(cx: float, cy: float, w: float, h: float) -> SceneMesh:
    x0, x1, y0, y1 = cx - w / 2, cx + w / 2, cy - w / 2, cy + w / 2
    corners = np.array(
        [[x0, y0, 0], [x1, y0, 0], [x1, y1, 0], [x0, y1, 0], [x0, y0, h], [x1, y0, h], [x1, y1, h], [x0, y1, h]],
        dtype=np.float32,
    )
    faces = [
        [0, 1, 5],
        [0, 5, 4],
        [1, 2, 6],
        [1, 6, 5],
        [2, 3, 7],
        [2, 7, 6],
        [3, 0, 4],
        [3, 4, 7],
        [4, 5, 6],
        [4, 6, 7],
    ]
    return SceneMesh(corners, None, np.array(faces, dtype=np.uint32), None, (0.8, 0.3, 0.2))


@pytest.fixture(scope="module")
def renderer() -> GlSceneRenderer:
    r = GlSceneRenderer()
    r.set_meshes([_ground(), _box(30.0, 40.0, 20.0, 35.0)])
    yield r
    r.close()


def _local_pose(eye: list[float], target: list[float]) -> tuple[np.ndarray, np.ndarray]:
    pose = CameraPose.look_at(FRAME, np.array(eye), np.array(target))
    return pose.in_frame(FRAME)


def test_principal_ray_hits_the_look_at_target(renderer: GlSceneRenderer) -> None:
    k = Intrinsics.from_horizontal_fov(640, 480, 60.0)
    position, rotation = _local_pose([-50.0, -150.0, 80.0], [0.0, 0.0, 0.0])
    frame = renderer.render(position, rotation, k)
    centre = frame.xyz[240, 320]
    assert frame.valid[240, 320]
    assert np.allclose(centre, [0.0, 0.0, 0.0], atol=0.6)  # half a pixel's footprint


def test_xyz_reprojects_onto_its_own_pixel(renderer: GlSceneRenderer) -> None:
    k = Intrinsics(800, 600, 700.0, 380.0, 310.0)  # off-centre principal point on purpose
    position, rotation = _local_pose([120.0, -90.0, 60.0], [10.0, 20.0, 5.0])
    frame = renderer.render(position, rotation, k)
    rows, cols = np.nonzero(frame.valid)
    pick = np.random.default_rng(0).choice(len(rows), 500, replace=False)
    xyz = frame.xyz[rows[pick], cols[pick]].astype(np.float64)
    cam = (xyz - position) @ rotation
    u = cam[:, 0] / cam[:, 2] * k.focal_px + k.cx
    v = cam[:, 1] / cam[:, 2] * k.focal_px + k.cy
    err = np.hypot(u - (cols[pick] + 0.5), v - (rows[pick] + 0.5))
    assert np.median(err) < 0.1
    assert np.max(err) < 0.75


def test_sky_is_invalid_and_box_occludes_ground(renderer: GlSceneRenderer) -> None:
    k = Intrinsics.from_horizontal_fov(320, 240, 70.0)
    position, rotation = _local_pose([30.0, -60.0, 20.0], [30.0, 100.0, 30.0])  # looking north, slightly up
    frame = renderer.render(position, rotation, k)
    assert not frame.valid[0, 160]  # top centre is sky
    hit = frame.xyz[120, 160]
    assert frame.valid[120, 160]
    assert hit[1] == pytest.approx(30.0, abs=0.5)  # the south face of the box at y = 40 - 10
    assert np.allclose(frame.color[120, 160], [204, 76, 51], atol=1)  # flat box colour
