"""Full-bake on_ready + O(1) render_submit + mutation API."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from nodes.tilemap._fakes import (
    FakeCanvas,
    make_assets,
    make_texture,
)

from raylib.enums import TextureFilter

from plyunit.nodes.tilemap.schemas import ChunkRT, MapConfig, MapSettingsRT, TilesetRuntime
from plyunit.nodes.tilemap import TileMapNode


@pytest.fixture(autouse=True)
def _canvas():
    canvas = FakeCanvas()
    canvas.draw_texture = canvas.draw_texture_region  # type: ignore[attr-defined]
    yield canvas


def _make_node(canvas: FakeCanvas) -> TileMapNode:
    node = TileMapNode(
        name="tm", pass_name="world", margin_chunks=1, max_loaded_chunks=64
    )
    node.one = MagicMock(return_value=SimpleNamespace(canvas=canvas))
    node.tile_size = 16
    node.chunk_size = 2
    texture = make_texture("grass")
    assets = make_assets({"grass": texture})
    node.config = MapConfig(
        settings=MapSettingsRT(
            tile_size=(16, 16),
            chunk_size=2,
            encoding="array",
            background_color=(0, 0, 0, 255),
        ),
        tilesets={1: TilesetRuntime(gid=1, asset_id="grass")},
        layers={
            "1": {"name": "Base", "render_mode": "baked", "y_sort_enabled": False},
            "2": {
                "name": "Props",
                "render_mode": "tiles",
                "y_sort_enabled": True,
            },
        },
        chunks={
            "0,0": ChunkRT(
                chunk_x=0,
                chunk_y=0,
                raw_layers={"1": [1, 0, 0, 0], "2": [0, 1, 0, 0]},
                gid_arrays={},
                decoded=False,
            ),
            "1,0": ChunkRT(
                chunk_x=1,
                chunk_y=0,
                raw_layers={"1": [1, 1, 0, 0]},
                gid_arrays={},
                decoded=False,
            ),
        },
    )
    def _one(query, **kwargs):
        if query == "@Assets":
            return assets
        return SimpleNamespace(canvas=canvas)

    node.one = MagicMock(side_effect=_one)
    node.one_or_none = MagicMock(
        side_effect=lambda query, **kwargs: assets if query == "@Assets" else None
    )
    return node


def test_on_ready_full_bakes_baked_layers_nearest_filter(
    _canvas: FakeCanvas,
) -> None:
    node = _make_node(_canvas)
    node.on_ready()

    # Layer "1" auto → baked for both chunks; layer "2" tiles → no bake.
    assert ("0,0", "1") in node._baked_render
    assert ("1,0", "1") in node._baked_render
    assert ("0,0", "2") not in node._baked_render

    mipmaps = [c for c in _canvas.calls if c[0] == "mipmap"]
    filters = [c for c in _canvas.calls if c[0] == "filter"]
    assert len(mipmaps) == 0
    assert len(filters) == 2
    assert all(c[2] is TextureFilter.TEXTURE_FILTER_POINT for c in filters)

    # gid_arrays decoded
    # pyrefly: ignore [missing-attribute]
    assert node.config.chunks["0,0"].decoded is True
    # pyrefly: ignore [missing-attribute]
    assert node.config.chunks["0,0"].gid_arrays["1"] == [1, 0, 0, 0]


def test_render_submit_does_not_bake(_canvas: FakeCanvas) -> None:
    node = _make_node(_canvas)
    node.on_ready()
    loads_after_ready = sum(1 for c in _canvas.calls if c[0] == "load")
    mip_after_ready = sum(1 for c in _canvas.calls if c[0] == "mipmap")

    renderer = MagicMock()
    node.render_submit(renderer)

    loads_after_submit = sum(1 for c in _canvas.calls if c[0] == "load")
    mip_after_submit = sum(1 for c in _canvas.calls if c[0] == "mipmap")
    assert loads_after_submit == loads_after_ready
    assert mip_after_submit == mip_after_ready
    assert renderer.render_sprite.called


def test_set_tile_updates_without_rebake(_canvas: FakeCanvas) -> None:
    node = _make_node(_canvas)
    node.on_ready()
    assert node.set_tile(16, 0, 5, layer_id="1") is True
    assert node.get_gid_at(16, 0, layer_id="1") == 5
    # No re-bake: still only the original baked entries
    assert len(node._baked_render) == 2


def test_fill(_canvas: FakeCanvas) -> None:
    node = _make_node(_canvas)
    node.on_ready()
    n = node.fill((0, 0, 16, 16), 7, layer_id="1")
    assert n >= 1


@pytest.mark.parametrize("layer_id", ["1", "3"])
def test_mutation_before_ready_does_not_skip_other_layers(
    _canvas: FakeCanvas, layer_id: str
) -> None:
    node = _make_node(_canvas)
    assert node.config is not None
    chunk = node.config.chunks["0,0"]
    node.config.settings.encoding = "csv"
    node.config.layers["2"].update(render_mode="baked", y_sort_enabled=False)
    chunk.raw_layers = {"1": "1,0,0,0", "2": "0,1,0,0"}

    assert node.set_tile(16, 0, 1, layer_id) is True
    assert chunk.decoded is False
    node.on_ready()

    assert chunk.decoded is True
    assert chunk.gid_arrays["2"] == [0, 1, 0, 0]
    assert chunk.gid_arrays[layer_id][1] == 1
    assert ("0,0", "1") in node._baked_render
    assert ("0,0", "2") in node._baked_render


@pytest.mark.parametrize(
    ("rect", "expected"),
    [
        ((0.0, 0.0, 0.25, 0.25), 1),
        ((15.75, 15.75, 0.5, 0.5), 4),
        ((15.5, 0.0, 0.5, 16.0), 1),
        ((16.0, 0.0, 16.0, 16.0), 1),
        ((0.0, 0.0, 0.0, 16.0), 0),
        ((0.0, 0.0, 16.0, -1.0), 0),
    ],
)
def test_fill_uses_half_open_fractional_bounds(
    _canvas: FakeCanvas, rect: tuple[float, float, float, float], expected: int
) -> None:
    node = _make_node(_canvas)

    assert node.fill(rect, 7, layer_id="1") == expected
    assert node.fill(rect, 7, layer_id="1") == 0
    assert _canvas.loads == []


def test_streaming_unload_retains_bakes_until_destroy(_canvas: FakeCanvas) -> None:
    node = _make_node(_canvas)
    node.on_ready()
    targets = dict(node._baked_render)

    node._chunk_tile.unload_all()

    assert len(node._chunk_tile) == 0
    assert node._baked_render == targets
    assert _canvas.unloaded == []

    node.destroy()

    assert node._baked_render == {}
    assert len(_canvas.unloaded) == len(targets)
    assert all(
        any(target is unloaded for unloaded in _canvas.unloaded)
        for target in targets.values()
    )


def test_properties_bounds_and_empty_config(_canvas: FakeCanvas) -> None:
    empty = TileMapNode(name="empty", pass_name="world", margin_chunks=1, max_loaded_chunks=4)
    assert empty.get_render_bounds() is None
    assert empty.get_gid_at(0, 0, "1") is None
    assert empty.set_tile(0, 0, 1, "1") is False
    assert empty.get_physics_bodies_in_chunk("0,0") == []
    assert empty._visible_chunk_keys() == set()
    empty.on_ready()  # no-op when config is None

    empty.tile_size = (16, 32)
    assert empty._tile_size_pair() == (16, 32)
    empty.max_loaded_chunks = 0
    assert empty.max_loaded_chunks == 1
    empty.max_loads_per_update = -5
    assert empty.max_loads_per_update == 0

    node = _make_node(_canvas)
    node.on_ready()
    bounds = node.get_render_bounds()
    assert bounds == (0.0, 0.0, 64.0, 32.0)

    # out-of-range chunk & missing layer queries
    assert node.get_gid_at(999, 999, "1") is None
    assert node.get_gid_at(0, 0, "missing") is None
    assert node.set_tile(999, 999, 1, "1") is False
    assert node.get_physics_bodies_in_chunk("9,9") == []


def test_oversized_tile_bake_skip_and_submit(_canvas: FakeCanvas) -> None:
    node = _make_node(_canvas)
    big_tex = make_texture("tree", width=32, height=48, source_rect=(0.0, 0.0, 32.0, 48.0))
    assets = make_assets({"tree": big_tex})
    assert node.config is not None
    node.config.tilesets = {
        1: TilesetRuntime(gid=1, asset_id="tree"),
        2: TilesetRuntime(gid=2, asset_id="missing_asset"),
    }
    node.one = MagicMock(
        side_effect=lambda query, **kwargs: assets
        if query == "@Assets"
        else SimpleNamespace(canvas=_canvas)
    )
    node.one_or_none = MagicMock(
        side_effect=lambda query, **kwargs: assets if query == "@Assets" else None
    )
    node.on_ready()

    # Overhang recorded: (32-16, 48-16) = (16, 32)
    assert node._max_overhang == (16.0, 32.0)
    # Only oversized tiles exist in layer "1", so no RT allocated
    assert ("0,0", "1") not in node._baked_render
    assert ("1,0", "1") not in node._baked_render
    assert node.get_render_bounds() == (0.0, -32.0, 80.0, 64.0)

    # Submitting draws the oversized tiles individually
    renderer = MagicMock()
    node.render_submit(renderer)
    assert renderer.render_sprite.called

    # Camera visibility widens by overhang
    cam = MagicMock()
    cam.get_view_rect.return_value = (0.0, 0.0, 32.0, 32.0)
    node._scene_tree = SimpleNamespace(active_camera=cam)  # type: ignore[assignment]
    assert "0,0" in node._visible_chunk_keys()
    cam.get_view_rect.return_value = (10.0, 10.0, 10.0, 10.0)
    assert node._visible_chunk_keys() == set()


def test_physics_spawn_despawn_bridge_and_override(_canvas: FakeCanvas) -> None:
    node = _make_node(_canvas)
    assert node.config is not None
    body = {
        "world_pos": (8.0, 8.0),
        "shape": {"kind": "box", "offset": (0.0, 0.0), "size": (16.0, 16.0)},
        "physics_layer": 1,
        "physics_mask": 1,
    }
    node.config.chunks["0,0"].baked_physics = {"1": {"bodies": [body]}}  # type: ignore[dict-item]
    assert len(node.get_physics_bodies_in_chunk("0,0")) == 1
    assert len(node.get_physics_bodies_in_chunk("0,0", layer_id="1")) == 1
    assert node.get_physics_bodies_in_chunk("0,0", layer_id="2") == []

    physics = MagicMock()
    physics.add_static_box.return_value = 42
    node.one_or_none = MagicMock(
        side_effect=lambda query, **kwargs: physics if query == "@Physics" else None
    )

    bridge = node.get_bridge()
    assert bridge is not None
    assert node.get_bridge() is bridge  # cached
    node._spawn_chunk_physics("0,0", node.config.chunks["0,0"])
    assert "0,0" in node._spawned_physics

    node._spawned_physics["0,0"] = [42]
    node._despawn_chunk_physics([42])
    node.destroy()
    physics.remove_static.assert_called()

    # Subclass overriding _spawn_static_body
    class CustomTM(TileMapNode):
        def _spawn_static_body(self, body):  # type: ignore[override]
            return "custom-handle"

    custom = CustomTM(name="c", pass_name="world", margin_chunks=1, max_loaded_chunks=4)
    custom.config = node.config
    custom._spawn_chunk_physics("0,0", node.config.chunks["0,0"])
    assert custom._spawned_physics["0,0"] == ["custom-handle"]
    assert custom._invalidate_chunk("0,0", node.config.chunks["0,0"], "1") is None


def test_bake_layer_exception_unloads_rt(_canvas: FakeCanvas) -> None:
    node = _make_node(_canvas)
    node.on_ready()
    node._baked_render.clear()

    def boom(*args, **kwargs):
        raise RuntimeError("draw failed")

    _canvas.draw_texture = boom  # type: ignore[attr-defined]
    assert node.config is not None
    with pytest.raises(RuntimeError, match="draw failed"):
        node._bake_chunk_layer("0,0", node.config.chunks["0,0"], "1")
    assert ("0,0", "1") not in node._baked_render
    assert len(_canvas.unloaded) == 1


def test_load_map_on_objects_and_sync_physics_fallback(
    _canvas: FakeCanvas, tmp_path
) -> None:
    import json

    map_data = {
        "settings": {
            "tile_size": [16, 16],
            "chunk_size": 2,
            "encoding": "array",
            "background_color": [0, 0, 0, 255],
        },
        "tilesets": {
            "1": {
                "gid": 1,
                "asset_id": "grass",
                "physics": {"shape": {"kind": "box"}},
            }
        },
        "chunks": {
            "0,0": {
                "chunk_x": 0,
                "chunk_y": 0,
                "layers": {"1": [1, 0, 0, 0]},
                "baked_physics": {},
            }
        },
        "objects": [{"id": 1, "name": "spawn", "type": "point", "x": 8, "y": 8}],
    }
    path = tmp_path / "m.json"
    path.write_text(json.dumps(map_data), encoding="utf-8")

    from plyunit.utils.io import reset_io_state, set_asset_root

    received: list = []
    node = TileMapNode(name="tm", pass_name="world", margin_chunks=1, max_loaded_chunks=4)
    node._background_bake_enabled = False
    set_asset_root(tmp_path)
    try:
        with pytest.warns(DeprecationWarning):
            node.load_map("vfs://m.json", on_objects=lambda objs: received.extend(objs))
    finally:
        reset_io_state()
    assert len(received) == 1

    # _rebake_chunk_physics runs cleanly on loaded chunk
    assert node.config is not None
    node._chunk_tile._loaded = {"0,0": node.config.chunks["0,0"]}  # type: ignore[attr-defined]
    node._rebake_chunk_physics("0,0", node.config.chunks["0,0"])
