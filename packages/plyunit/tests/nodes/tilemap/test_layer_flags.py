from __future__ import annotations

from unittest.mock import MagicMock

from nodes.tilemap._fakes import FakeRenderTexture, gid_entry, make_texture

from plyunit.nodes import tilemap
from plyunit.nodes.tilemap._mesher import (
    generate_merged_rectangles,
    generate_merged_rectangles_grouped,
)
from plyunit.nodes.tilemap import TileMapNode
from plyunit.nodes.tilemap.schemas import parse_map_config


def test_public_tilemap_helper_exports() -> None:
    for name in (
        "DECODER_REGISTRY",
        "ENCODER_REGISTRY",
        "bake_all_chunks",
        "bake_chunk_physics",
        "build_gid_physics_map",
        "source_size",
        "tile_dest_rect",
        "tile_is_oversized",
        "tile_overhang",
    ):
        assert hasattr(tilemap, name), f"Missing public export: {name}"


def test_nonsquare_tile_geometry_and_mesher() -> None:
    assert tilemap.tile_dest_rect(2, 3, (16, 24), 16, 24) == (32.0, 72.0, 16.0, 24.0)
    assert tilemap.tile_dest_rect(0, 0, (16, 24), 16, 40) == (0.0, -16.0, 16.0, 40.0)
    assert tilemap.tile_is_oversized((16, 24), 16, 24) is False
    assert tilemap.tile_is_oversized((16, 24), 16, 25) is True
    assert tilemap.tile_overhang((16, 24), 20, 30) == (4.0, 6.0)

    grid = [[1, 1], [1, 1]]
    assert generate_merged_rectangles(grid, (16.0, 24.0), lambda v: v == 1) == [
        (0.0, 0.0, 32.0, 48.0)
    ]
    assert generate_merged_rectangles_grouped(grid, (16.0, 24.0)) == [
        (0.0, 0.0, 32.0, 48.0, 1)
    ]


def test_bake_respects_null_encoding_and_physics_enabled_and_nonsquare() -> None:
    raw = {
        "version": "2.0",
        "settings": {
            "tile_size": [16, 24],
            "chunk_size": 2,
            "encoding": "csv",
            "background_color": [20, 20, 30, 255],
        },
        "tilesets": {
            "1": {
                "gid": 1,
                "asset_id": "wall",
                "physics": {
                    "layer": 1,
                    "mask": 1,
                    "shape": {
                        "kind": "box",
                        "offset": [0.0, 0.0],
                        "size": [16.0, 24.0],
                    },
                },
            }
        },
        "layers": {
            "1": {"name": "Solid", "physics_enabled": True},
            "2": {"name": "BG", "physics_enabled": False},
        },
        "chunks": {
            "0,0": {
                "chunk_x": 0,
                "chunk_y": 0,
                "encoding": None,
                "layers": {
                    "1": "1,1,0,0",
                    "2": "1,1,1,1",
                },
            }
        },
    }

    baked = tilemap.bake_all_chunks(raw, dict(tilemap.DECODER_REGISTRY))
    assert "0,0" in baked
    assert "1" in baked["0,0"]
    assert "2" not in baked["0,0"]
    bodies = baked["0,0"]["1"]["bodies"]
    assert len(bodies) == 1
    assert bodies[0]["shape"]["size"] == (32.0, 24.0)


def test_node_enforces_visible_opacity_physics_enabled_and_nonsquare() -> None:
    node = TileMapNode(pass_name="world", margin_chunks=0, max_loaded_chunks=16)
    node.config = parse_map_config({
        "settings": {
            "tile_size": [16, 24],
            "chunk_size": 2,
            "encoding": "array",
            "background_color": [20, 20, 30, 255],
        },
        "layers": {
            "1": {"name": "Hidden", "visible": False, "render_mode": "tiles"},
            "2": {
                "name": "Fade",
                "visible": True,
                "opacity": 0.5,
                "render_mode": "tiles",
            },
            "3": {
                "name": "BakedFade",
                "visible": True,
                "opacity": 0.25,
                "render_mode": "baked",
            },
        },
        "chunks": {
            "0,0": {
                "chunk_x": 0,
                "chunk_y": 0,
                "layers": {
                    "1": [1, 0, 0, 0],
                    "2": [0, 0, 1, 0],
                    "3": [1, 0, 0, 0],
                },
                "baked_physics": {
                    "1": {
                        "bodies": [
                            {
                                "shape": {
                                    "kind": "box",
                                    "offset": [0, 0],
                                    "size": [16, 24],
                                },
                                "world_pos": [0, 0],
                                "physics_layer": 1,
                                "physics_mask": 1,
                                "is_one_way": False,
                                "friction": 0.5,
                                "restitution": 0.0,
                            }
                        ]
                    }
                },
            }
        },
    })
    node.tile_size_x = 16
    node.tile_size_y = 24
    node.chunk_size = 2
    assert node.tile_size == 16
    assert node.get_render_bounds() == (0.0, 0.0, 32.0, 48.0)

    node._gid_map[1] = gid_entry(make_texture("t", 16, 24), tile_size=(16, 24))  # type: ignore[arg-type]
    node._baked_render[("0,0", "3")] = FakeRenderTexture(make_texture("b", 32, 48))

    queue = MagicMock()
    node.one = MagicMock(
        return_value=MagicMock(get_asset=MagicMock(side_effect=KeyError("missing")))
    )
    node.one_or_none = MagicMock(return_value=None)
    node.render_submit(queue)

    # Layer 1 hidden -> skipped; layer 2 prop tile + layer 3 baked quad submitted
    assert queue.render_sprite.call_count == 2
    tints = [c.kwargs["tint"] for c in queue.render_sprite.call_args_list]
    assert (255, 255, 255, 128) in tints
    assert (255, 255, 255, 64) in tints
    dests = [c.kwargs["dest"] for c in queue.render_sprite.call_args_list]
    assert (0.0, 24.0, 16.0, 24.0) in dests
    assert (0.0, 0.0, 32.0, 48.0) in dests

    # physics_enabled=False prevents spawning layer 1's baked body
    node.config.layers["1"]["physics_enabled"] = False
    spawned = MagicMock(return_value="h1")
    node._spawn_static_body = spawned  # type: ignore[method-assign]
    node._spawn_chunk_physics("0,0", node.config.chunks["0,0"])
    spawned.assert_not_called()
