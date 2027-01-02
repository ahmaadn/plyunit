from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from nodes.tilemap._fakes import (
    FakeCanvas,
    FakeRenderTexture,
    gid_entry,
    make_assets,
    make_texture,
)

from plyunit.nodes.tilemap import TileMapNode
from plyunit.nodes.tilemap.schemas import parse_map_config


@pytest.fixture
def mock_assets():
    regions = {
        alias: make_texture(
            alias,
            256,
            128,
            parent_id="terrain",
            source_rect=(float(i * 16), 0.0, 16.0, 16.0),
        )
        for i, alias in enumerate(("grass", "water", "tree"))
    }
    return make_assets(regions)


@pytest.fixture
def tilemap_service(mock_assets):
    canvas = FakeCanvas()
    canvas.draw_texture = canvas.draw_texture_region  # type: ignore[attr-defined]
    service = TileMapNode(pass_name="world", margin_chunks=1, max_loaded_chunks=64)
    service._test_canvas = canvas

    def resolve_one(query, *args, **kwargs):
        # Canvas via Renderer; Assets for GID resolution; others absent.
        if query == "@Renderer":
            return SimpleNamespace(canvas=canvas)
        if query == "@Assets":
            return mock_assets
        return None

    service.one_or_none = MagicMock(side_effect=resolve_one)
    service.one = MagicMock(side_effect=resolve_one)
    return service


def test_tilemap_service_load_map(tilemap_service, tmp_path):
    map_config = {
        "settings": {
            "tile_size": [16, 16],
            "chunk_size": 8,
            "encoding": "array",
            "background_color": [0, 0, 0, 255],
        },
        "tilesets": {"1": {"gid": 1, "asset_id": "terrain"}},
        "chunks": {
            "0,0": {
                "chunk_x": 0,
                "chunk_y": 0,
                "layers": {"1": [1, 2, 3]},
                "baked_physics": {},
            }
        },
    }

    from plyunit.utils.io import reset_io_state, set_asset_root

    config_file = tmp_path / "map.json"
    with open(config_file, "w") as f:
        json.dump(map_config, f)

    set_asset_root(tmp_path)
    try:
        tilemap_service.load_map("vfs://map.json")
    finally:
        reset_io_state()

    assert tilemap_service.tile_size == 16
    assert tilemap_service.chunk_size == 8
    assert tilemap_service.config is not None
    assert "0,0" in tilemap_service.config.chunks


def test_tilemap_service_on_ready_and_baking(tilemap_service):
    tilemap_service.config = parse_map_config({
        "settings": {
            "tile_size": [16, 16],
            "chunk_size": 2,
            "encoding": "array",
            "background_color": [0, 0, 0, 255],
        },
        "tilesets": {
            "1": {"gid": 1, "asset_id": "grass"},
            "2": {"gid": 2, "asset_id": "water"},
            "3": {"gid": 3, "asset_id": "tree"},
        },
        "layers": {
            "1": {"name": "Base", "render_mode": "baked"},
            "2": {"name": "Props", "render_mode": "tiles"},
        },
        "chunks": {
            "0,0": {
                "chunk_x": 0,
                "chunk_y": 0,
                "layers": {
                    "1": [1, 2, 0, 3],  # 4 tiles for 2x2 chunk
                    "2": [0, 0, 3, 0],  # Prop layer (should not be baked)
                },
            }
        },
    })

    tilemap_service.chunk_size = 2
    tilemap_service.tile_size = 16
    tilemap_service.on_ready()

    # Verify GID mapping
    assert 1 in tilemap_service._gid_map
    assert 2 in tilemap_service._gid_map
    assert 3 in tilemap_service._gid_map

    # Verify Baking via canvas from Renderer (query one)
    canvas = tilemap_service._test_canvas
    assert canvas.loads == [(32, 32)]
    assert len(canvas.draws) == 3  # layer 1 tiles 1, 2, 3 (0 skipped)
    assert ("0,0", "1") in tilemap_service._baked_render


def test_tilemap_service_render_submit(tilemap_service):
    tilemap_service.config = parse_map_config({
        "settings": {
            "tile_size": [16, 16],
            "chunk_size": 2,
            "encoding": "array",
            "background_color": [0, 0, 0, 255],
        },
        "layers": {
            "1": {"name": "Base", "render_mode": "baked", "y_sort_enabled": False},
            "2": {"name": "Props", "y_sort_enabled": False},
        },
        "chunks": {
            "0,0": {
                "chunk_x": 0,
                "chunk_y": 0,
                "layers": {"1": [1, 1, 1, 1], "2": [0, 0, 3, 0]},
            }
        },
    })
    tilemap_service.chunk_size = 2
    tilemap_service.tile_size = 16

    # Inject baked chunk layer 1 and a borrowed prop handle.
    mock_texture = make_texture("baked", 32, 32)
    tilemap_service._baked_render[("0,0", "1")] = FakeRenderTexture(mock_texture)
    prop_texture = make_texture("tree")
    tilemap_service._gid_map[3] = gid_entry(prop_texture)

    queue = MagicMock()

    # Mock camera resolution to None
    tilemap_service.one_or_none = MagicMock(return_value=None)

    # Submit without camera
    tilemap_service.render_submit(queue)

    # Expect 2 typed submissions: 1 baked chunk, 1 prop tile.
    assert queue.render_sprite.call_count == 2

    # Call 1 (Baked chunk)
    _, kwargs1 = queue.render_sprite.call_args_list[0]
    assert kwargs1["texture"] is mock_texture
    assert kwargs1["z"] == 0.0
    assert kwargs1["source"] == (0, 32, 32, -32)
    assert kwargs1["dest"] == (0, 0, 32, 32)

    # Call 2 (Prop tile flat: y_sort_enabled default False)
    _, kwargs2 = queue.render_sprite.call_args_list[1]
    assert kwargs2["texture"] is prop_texture
    assert kwargs2["z"] == 0.0
    assert kwargs2["y_sort"] is False
    assert kwargs2["y_sort_origin"] == 0.0
    assert kwargs2["dest"] == (0, 16, 16, 16)


def test_tilemap_prop_layer_y_sort_enabled(tilemap_service):
    tilemap_service.config = parse_map_config({
        "settings": {
            "tile_size": [16, 16],
            "chunk_size": 2,
            "encoding": "array",
            "background_color": [0, 0, 0, 255],
        },
        "layers": {
            "1": {"name": "Base", "render_mode": "baked"},
            "2": {"name": "Props", "y_sort_enabled": True},
        },
        "chunks": {
            "0,0": {
                "chunk_x": 0,
                "chunk_y": 0,
                "layers": {"1": [1, 1, 1, 1], "2": [0, 0, 3, 0]},
            }
        },
    })
    tilemap_service.chunk_size = 2
    tilemap_service.tile_size = 16
    mock_texture = make_texture("baked", 32, 32)
    tilemap_service._baked_render[("0,0", "1")] = FakeRenderTexture(mock_texture)
    tilemap_service._gid_map[3] = gid_entry(make_texture("tree"))
    queue = MagicMock()
    tilemap_service.one_or_none = MagicMock(return_value=None)
    tilemap_service.render_submit(queue)

    assert queue.render_sprite.call_count == 2
    _, kwargs = queue.render_sprite.call_args_list[1]
    assert kwargs["y_sort"] is True
    assert kwargs["y_sort_origin"] == 16.0
    assert kwargs["z"] == 16.0


def test_tilemap_layer_render_mode_baked(tilemap_service):
    tilemap_service.config = parse_map_config({
        "settings": {
            "tile_size": [16, 16],
            "chunk_size": 2,
            "encoding": "array",
            "background_color": [0, 0, 0, 255],
        },
        "tilesets": {
            "1": {"gid": 1, "asset_id": "grass"},
            "3": {"gid": 3, "asset_id": "tree"},
        },
        "layers": {
            "1": {"name": "Base", "render_mode": "baked"},
            "2": {
                "name": "Roof",
                "render_mode": "baked",
                "y_sort_enabled": False,
                "z_offset": 5,
            },
        },
        "chunks": {
            "0,0": {
                "chunk_x": 0,
                "chunk_y": 0,
                "layers": {
                    "1": [1, 1, 1, 1],
                    "2": [0, 0, 3, 0],
                },
            }
        },
    })
    tilemap_service.chunk_size = 2
    tilemap_service.tile_size = 16
    tilemap_service.on_ready()

    assert ("0,0", "1") in tilemap_service._baked_render
    assert ("0,0", "2") in tilemap_service._baked_render

    queue = MagicMock()
    tilemap_service.one_or_none = MagicMock(return_value=None)
    tilemap_service.render_submit(queue)

    assert queue.render_sprite.call_count == 2
    zs = [c.kwargs["z"] for c in queue.render_sprite.call_args_list]
    assert 0.0 in zs  # base
    assert 5.0 in zs  # layer 2 z_offset 5


def test_tilemap_baked_clamped_by_y_sort(tilemap_service):
    tilemap_service.config = parse_map_config({
        "settings": {
            "tile_size": [16, 16],
            "chunk_size": 2,
            "encoding": "array",
            "background_color": [0, 0, 0, 255],
        },
        "layers": {
            "1": {"name": "Base", "render_mode": "baked"},
            "2": {
                "name": "Props",
                "render_mode": "baked",
                "y_sort_enabled": True,
            },
        },
        "chunks": {
            "0,0": {
                "chunk_x": 0,
                "chunk_y": 0,
                "layers": {"1": [1, 1, 1, 1], "2": [0, 0, 3, 0]},
            }
        },
    })
    tilemap_service.chunk_size = 2
    tilemap_service.tile_size = 16
    tilemap_service._baked_render[("0,0", "1")] = FakeRenderTexture(
        make_texture("baked", 32, 32)
    )
    tilemap_service._gid_map[3] = gid_entry(make_texture("tree"))
    assert tilemap_service._effective_render_mode("2") == "tiles"

    queue = MagicMock()
    tilemap_service.one_or_none = MagicMock(return_value=None)
    tilemap_service.render_submit(queue)
    assert queue.render_sprite.call_count == 2
    assert queue.render_sprite.call_args.kwargs["y_sort"] is True


def test_parse_map_type_isometric_normalized(tilemap_service):
    cfg = parse_map_config({
        "map_type": "isometric",
        "settings": {
            "tile_size": [16, 16],
            "chunk_size": 2,
            "encoding": "array",
            "background_color": [0, 0, 0, 255],
        },
        "chunks": {},
    })
    assert cfg.map_type == "orthogonal"


def test_tilemap_service_render_submit_culling(tilemap_service):
    tilemap_service.config = parse_map_config({
        # Each chunk covers 32x32 pixels.
        "settings": {
            "tile_size": [16, 16],
            "chunk_size": 2,
            "encoding": "array",
            "background_color": [0, 0, 0, 255],
        },
        "layers": {"1": {"name": "Base", "render_mode": "baked"}},
        "chunks": {
            "0,0": {"chunk_x": 0, "chunk_y": 0, "layers": {"1": [1]}},
            "10,10": {"chunk_x": 10, "chunk_y": 10, "layers": {"1": [1]}},
        },
    })
    tilemap_service.chunk_size = 2
    tilemap_service.tile_size = 16

    # Full-bake path: RTs must exist before render_submit (O(1) get only).
    tilemap_service._baked_render[("0,0", "1")] = FakeRenderTexture(
        make_texture("baked-near", 32, 32)
    )
    tilemap_service._baked_render[("10,10", "1")] = FakeRenderTexture(
        make_texture("baked-far", 32, 32)
    )
    for chunk in tilemap_service.config.chunks.values():
        chunk.gid_arrays["1"] = [1]
        chunk.decoded = True

    queue = MagicMock()
    camera = MagicMock()
    # Camera views world from 0,0 to 100,100. Chunk 10,10 is at 320,320,
    # so it's outside.
    camera.get_view_rect.return_value = (0, 0, 100, 100)
    tilemap_service._scene_tree = SimpleNamespace(active_camera=camera)  # type: ignore[assignment]

    tilemap_service.render_submit(queue)

    # Visible chunk 0,0 submitted; 10,10 culled (outside view + margin).
    assert queue.render_sprite.call_count == 1

    tilemap_service.render_submit(queue)

    # 10,10 is still culled; 0,0 submitted again → total 2 submissions.
    assert queue.render_sprite.call_count == 2


def test_tilemap_destroy_defers_teardown_when_scene_defers_ops(tilemap_service):
    """Regression: destroy() during _defer_tree_ops must defer physics/RT teardown."""
    physics = MagicMock()
    canvas = tilemap_service._test_canvas

    def resolve_one(query, *args, **kwargs):
        if query == "@Physics":
            return physics
        if query == "@Renderer":
            return SimpleNamespace(canvas=canvas)
        return None

    tilemap_service.one_or_none = MagicMock(side_effect=resolve_one)
    tilemap_service.one = MagicMock(side_effect=resolve_one)

    tilemap_service._spawned_physics[("0,0", "col")] = [101, 102]
    rt = FakeRenderTexture(make_texture("baked", 32, 32))
    tilemap_service._baked_render[("0,0", "1")] = rt

    enqueued: list[object] = []
    scene = SimpleNamespace(
        _defer_tree_ops=True,
        _enqueue_destroy=lambda node: enqueued.append(node),
    )
    tilemap_service._scene_tree = scene  # type: ignore[assignment]

    # Deferred destroy keeps resources alive until on_exit_tree runs.
    tilemap_service.destroy()
    assert enqueued == [tilemap_service]
    assert tilemap_service._spawned_physics == {("0,0", "col"): [101, 102]}
    assert tilemap_service._baked_render == {("0,0", "1"): rt}
    physics.remove_static.assert_not_called()

    # Flush runs on_exit_tree -> tears down physics and baked RTs.
    tilemap_service.on_exit_tree()
    assert tilemap_service._spawned_physics == {}
    assert tilemap_service._baked_render == {}
    assert physics.remove_static.call_count == 2
    assert rt in canvas.unloaded
