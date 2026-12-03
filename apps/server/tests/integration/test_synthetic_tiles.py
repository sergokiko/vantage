from pathlib import Path

import numpy as np
import pytest

from locator.domain.camera.intrinsics import Intrinsics
from locator.domain.camera.pose import CameraPose
from locator.domain.geo.frames import EnuFrame, Geodetic
from locator.i12e.tiles.glb_decoder import decode_glb
from locator.i12e.tiles.local_tileset_source import LocalTilesetSource
from locator.i12e.tiles.synthetic.synthetic_city import SyntheticCityConfig, write_synthetic_tileset
from locator.i12e.tiles.tiles_reference_scene import TilesReferenceScene
from locator.i12e.tiles.tileset_traverser import LodPolicy, TilesetTraverser

pytestmark = pytest.mark.slow

CFG = SyntheticCityConfig(ground_px=1024)


@pytest.fixture(scope="module")
def tileset(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_synthetic_tileset(CFG, tmp_path_factory.mktemp("city"))


def test_glb_round_trip_keeps_geometry_in_the_tile_frame(tileset: Path) -> None:
    decoded = decode_glb((tileset.parent / "tile_0_0.glb").read_bytes())
    assert decoded.copyright == "Synthetic city (procedural)"
    ground, buildings = decoded.parts
    assert ground.texture is not None
    assert ground.positions[:, 2].max() == pytest.approx(0.0, abs=0.02)  # z-up restored after y-up storage
    assert buildings.positions[:, 2].max() > 9.0
    assert ground.positions[:, 0].min() == pytest.approx(-CFG.size_m / 2, abs=0.05)


def test_traversal_refines_near_the_centre_only(tileset: Path) -> None:
    source = LocalTilesetSource(tileset)
    centre = CFG.origin.with_height(CFG.origin.height).to_ecef()
    fine = TilesetTraverser(source).select(centre, LodPolicy(radius_m=2_000, near_error_m=1.0, error_per_m=0.0))
    assert sorted(t.uri.rsplit("/", 1)[-1] for t in fine) == [f"tile_{i}_{j}.glb" for i in range(2) for j in range(2)]
    coarse = TilesetTraverser(source).select(centre, LodPolicy(radius_m=2_000, near_error_m=10.0))
    assert [t.uri.rsplit("/", 1)[-1] for t in coarse] == ["root.glb"]
    far = TilesetTraverser(source).select(EnuFrame(CFG.origin).local_to_ecef(np.array([50_000.0, 0, 0])), LodPolicy())
    assert far == []


def test_scene_renders_and_lifts_pixels_to_the_surface(tileset: Path) -> None:
    scene = TilesReferenceScene(lambda: LocalTilesetSource(tileset), policy=LodPolicy(near_error_m=1.0))
    with scene.open(CFG.origin, 1_000.0) as view:
        assert view.attributions == ("Synthetic city (procedural)",)
        ground = view.ground_height(CFG.origin.lat, CFG.origin.lon)
        assert ground is not None
        assert ground == pytest.approx(CFG.origin.height, abs=0.05)

        g = CFG.origin.height  # the scene frame sits on the ellipsoid, so local z is ~ellipsoid height
        pose = CameraPose.look_at(view.frame, np.array([-150.0, -250.0, g + 180.0]), np.array([0.0, 0.0, g]))
        k = Intrinsics.from_horizontal_fov(640, 480, 70.0)
        rendered = view.render(pose, k)
        assert 0.6 < rendered.valid.mean() < 0.95  # city below, empty space beyond its edge
        assert rendered.image.std() > 20  # textured, not flat

        pts, ok = rendered.lift(np.array([[320.0, 240.0], [600.0, 470.0]]))
        assert ok.all()
        uv, depth = pose.project_ecef(pts, k)
        assert np.allclose(uv, [[320.5, 240.5], [600.5, 470.5]], atol=0.6)
        assert (depth > 0).all()


def test_the_synthetic_city_stands_up_from_its_ground(tileset: Path) -> None:
    """The flat-map check through the real renderer: modelled buildings, then the same city seen
    from far outside it (no mesh below)."""
    from locator.app.fine.relief import FLAT_RELIEF_M, relief_m

    scene = TilesReferenceScene(lambda: LocalTilesetSource(tileset), policy=LodPolicy(near_error_m=1.0))
    with scene.open(CFG.origin, 1_000.0) as view:
        relief = relief_m(view, CFG.origin)
        assert relief is not None
        assert relief > FLAT_RELIEF_M
        assert relief_m(view, EnuFrame(CFG.origin).local_to_geodetic(np.array([20_000.0, 0.0, 0.0]))) is None


def test_local_source_handles_paths_with_spaces(tmp_path: Path) -> None:
    folder = tmp_path / "a folder with spaces"
    folder.mkdir()
    (folder / "tileset.json").write_text('{"root": {}}')
    (folder / "child tile.glb").write_bytes(b"glTF")
    source = LocalTilesetSource(folder / "tileset.json")
    assert source.fetch(source.root_uri) == b'{"root": {}}'
    assert source.fetch(source.resolve(source.root_uri, "child%20tile.glb")) == b"glTF"


def test_lod_distance_ignores_terrain_height_but_not_the_antipode() -> None:
    from locator.i12e.tiles.tileset_traverser import _horizontal_distance, vertical_at

    centre = Geodetic(48.2, 16.37, 0.0).to_ecef()
    up = vertical_at(centre)
    on_a_mountain = Geodetic(48.2, 16.37, 1600.0).to_ecef()  # straight above: still "here"
    antipode = Geodetic(-48.2, 16.37 - 180.0, 0.0).to_ecef()
    assert _horizontal_distance(on_a_mountain, centre, up) < 1.0
    assert _horizontal_distance(antipode, centre, up) > 1_000_000
