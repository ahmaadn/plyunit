"""Flow-oriented unit tests for map_canvas._render."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from scripts.canvases.map_canvas import _render
from scripts.canvases.map_canvas._chunk_cache import compute_layer_order_and_tiers
from scripts.canvases.map_canvas._grid import EditorGrid
from scripts.core.models.editor_state import EditorStateService
from scripts.core.models.map_document import (
    ChunkModel,
    LayerMetaModel,
    MapDocument,
    MapObjectModel,
    TilePhysicsModel,
    TilesetEntryModel,
)
from tests.conftest import FakeTexture, make_map_canvas


@dataclass
class _FakeViewportRect:
    x: float = 0.0
    y: float = 0.0
    width: float = 800.0
    height: float = 600.0


def _fake_color(r: int, g: int, b: int, a: int = 255) -> SimpleNamespace:
    return SimpleNamespace(r=r, g=g, b=b, a=a)


def _setup(
    tmp_path: Path,
    *,
    mode: str = "three_tier",
    collision: bool = True,
    objects: bool = True,
) -> tuple[MagicMock, MapDocument]:
    doc = MapDocument.new_empty()
    doc.file_path = tmp_path / "map.json"
    doc.settings.tile_size = (16, 16)
    doc.settings.chunk_size = 4
    doc.tilesets[1] = TilesetEntryModel(
        gid=1,
        asset_id="grass",
        physics=TilePhysicsModel(
            shape={"kind": "box", "offset": (0, 0), "size": (16, 16)}
        ),
    )
    doc.tilesets[2] = TilesetEntryModel(
        gid=2,
        asset_id="tree",
        physics=TilePhysicsModel(
            shape={"kind": "circle", "offset": (8, 8), "radius": 6},
            is_one_way=True,
        ),
    )
    doc.tilesets[3] = TilesetEntryModel(
        gid=3,
        asset_id="missing",
        physics=TilePhysicsModel(
            shape={"kind": "polygon", "vertices": [(0, 0), (16, 0), (8, 16)]}
        ),
    )
    layer_id = doc.ensure_active_layer()
    doc.layers["bg"] = LayerMetaModel(name="BG", z_offset=-1, opacity=1.0)
    doc.layers["ys"] = LayerMetaModel(
        name="YSort", z_offset=1, opacity=0.8, y_sort_enabled=True
    )
    arr = [0] * 16
    arr[0] = 1
    arr[1] = 2
    arr[2] = 3
    chunk = ChunkModel(chunk_x=0, chunk_y=0, layers={layer_id: arr, "bg": arr, "ys": arr})
    doc.chunks["0,0"] = chunk

    project = MagicMock()
    project.workspace.active = doc
    project.editor.grid = SimpleNamespace(
        tile=True, chunk=True, origin=True, collision=collision, objects=objects
    )

    camera = MagicMock()
    camera.effective_zoom.return_value = 1.0
    camera.get_view_rect.return_value = (-64.0, -64.0, 256.0, 256.0)

    assets = MagicMock()
    assets.generation = 1
    tex_normal = FakeTexture(width=16, height=16)
    tex_tall = FakeTexture(width=32, height=48)
    assets.try_get_asset.side_effect = lambda aid: {
        "grass": tex_normal,
        "tree": tex_tall,
    }.get(aid)

    viewport = MagicMock()
    viewport.viewport = _FakeViewportRect()

    chunk_cache = MagicMock()
    chunk_cache.mode = mode
    chunk_cache.tier_plan = compute_layer_order_and_tiers(doc)
    chunk_cache.get_rt.return_value = None
    chunk_cache.get_placeholder_texture.return_value = SimpleNamespace(
        width=16, height=16
    )

    canvas = make_map_canvas(
        project=project,
        camera=camera,
        assets=assets,
        viewport=viewport,
        editor_state=EditorStateService(),
        grid=EditorGrid(visible=False),
        chunk_cache=chunk_cache,
    )
    return canvas, doc  # type: ignore[return-value]


def test_draw_map_three_tier_and_per_layer_modes(tmp_path: Path) -> None:
    with patch("scripts.canvases.map_canvas._render.pr") as mock_pr:
        mock_pr.Color.side_effect = _fake_color
        mock_pr.Vector2.side_effect = lambda x, y: (x, y)
        mock_pr.Rectangle.side_effect = lambda x, y, w, h: (x, y, w, h)

        # Three-tier mode without RT (direct tile fallback + y-sort + oversized)
        canvas, doc = _setup(tmp_path, mode="three_tier")
        doc.objects.append(MapObjectModel(type="hero", world_x=10.0, world_y=10.0))
        doc.selected_object_indices = [0]
        _render._draw_map(canvas, MagicMock())
        assert mock_pr.draw_rectangle.called
        assert mock_pr.draw_texture_pro.call_count > 0
        assert canvas._frame_tex_cache is None

        # Per-layer mode with RT hit for one layer
        mock_pr.reset_mock()
        canvas2, _ = _setup(tmp_path, mode="per_layer")
        fake_rt = SimpleNamespace(texture=SimpleNamespace(width=64, height=64))
        canvas2.chunk_cache.get_rt.side_effect = lambda key: (
            fake_rt if key[1] == "bg" else None
        )
        _render._draw_map(canvas2, MagicMock())
        assert mock_pr.draw_texture_pro.call_count > 0

        # No document -> returns immediately
        mock_pr.reset_mock()
        canvas2.project.workspace.active = None
        _render._draw_map(canvas2, MagicMock())
        mock_pr.draw_rectangle.assert_not_called()


def test_draw_tile_with_and_without_cache(tmp_path: Path) -> None:
    canvas, doc = _setup(tmp_path)
    tint = _fake_color(255, 255, 255, 255)
    with patch("scripts.canvases.map_canvas._render.pr") as mock_pr:
        mock_pr.Rectangle.side_effect = lambda x, y, w, h: (x, y, w, h)
        mock_pr.Vector2.side_effect = lambda x, y: (x, y)

        # Lookup via assets when gid_textures not supplied
        _render._draw_tile(canvas, doc, 1, 0, 0, 2, 3, 16, 16, tint)
        mock_pr.draw_texture_pro.assert_called_once()

        # Missing texture falls back to placeholder
        mock_pr.reset_mock()
        _render._draw_tile(canvas, doc, 3, 0, 0, 0, 0, 16, 16, tint)
        mock_pr.draw_texture_pro.assert_called_once()


def test_draw_collision_overlay_baked_and_unbaked_shapes(tmp_path: Path) -> None:
    canvas, doc = _setup(tmp_path)
    chunk = doc.chunks["0,0"]
    chunk.baked_physics["bg"] = {
        "bodies": [
            {
                "shape": {"kind": "box", "offset": (0, 0), "size": (32, 16)},
                "world_pos": (0.0, 0.0),
                "is_one_way": False,
            }
        ]
    }
    # Hidden layer baked physics should be skipped
    doc.layers["hidden"] = LayerMetaModel(
        name="Hidden", visible=False, physics_enabled=True
    )
    chunk.baked_physics["hidden"] = {
        "bodies": [
            {
                "shape": {"kind": "box", "offset": (0, 0), "size": (16, 16)},
                "world_pos": (0.0, 0.0),
            }
        ]
    }
    with patch("scripts.canvases.map_canvas._render.pr") as mock_pr:
        mock_pr.Color.side_effect = _fake_color
        mock_pr.Rectangle.side_effect = lambda x, y, w, h: (x, y, w, h)
        mock_pr.Vector2.side_effect = lambda x, y: (x, y)
        _render._draw_collision_overlay(canvas, doc, [chunk], 16, 16, 4, 1.5)
        # box (baked + unbaked) + circle + polygon lines
        assert mock_pr.draw_rectangle_rec.called
        assert mock_pr.draw_circle.called
        # 2 unbaked layers share arr with a 3-vertex polygon -> 6 lines total
        assert mock_pr.draw_line_ex.call_count == 6


def test_draw_objects_overlay_culls_offscreen(tmp_path: Path) -> None:
    canvas, doc = _setup(tmp_path)
    doc.objects = [
        MapObjectModel(type="in_view", world_x=50.0, world_y=50.0),
        MapObjectModel(type="far_away", world_x=5000.0, world_y=5000.0),
    ]
    doc.selected_object_indices = [0]

    with patch("scripts.canvases.map_canvas._render.pr") as mock_pr:
        mock_pr.Color.side_effect = _fake_color
        _render._draw_objects_overlay(
            canvas, doc, 1.0, 1.0, view_rect=(0.0, 0.0, 200.0, 200.0)
        )
        # Only the in-view object should be drawn (with extra selection ring)
        assert mock_pr.draw_circle.call_count == 1
        assert mock_pr.draw_circle_lines.call_count == 2
        mock_pr.draw_text.assert_called_once()


def test_draw_tool_preview_all_tools(tmp_path: Path) -> None:
    canvas, doc = _setup(tmp_path)
    doc.selected_tiles_rect = (0, 0, 2, 2)
    doc.pending_asset_id = "grass"
    doc.active_gid = 1
    canvas.hovered_cell = (1, 1)
    canvas._pending_stroke_cells = {(0, 0)}

    with patch("scripts.canvases.map_canvas._render.pr") as mock_pr:
        mock_pr.Color.side_effect = _fake_color
        mock_pr.Rectangle.side_effect = lambda x, y, w, h: (x, y, w, h)
        mock_pr.Vector2.side_effect = lambda x, y: (x, y)

        # Rect preview with pending asset
        canvas.editor_state.active_tool = "rect"
        canvas._rect_start = (0, 0)
        _render._draw_tool_preview(canvas, doc, 16, 16, 1.0)
        assert mock_pr.draw_texture_pro.called

        # Marquee preview
        mock_pr.reset_mock()
        canvas.editor_state.active_tool = "select_tiles"
        canvas._marquee_start = (0, 0)
        _render._draw_tool_preview(canvas, doc, 16, 16, 1.0)
        assert mock_pr.draw_rectangle_rec.call_count >= 2

        # Paint preview with active_gid (no pending asset)
        mock_pr.reset_mock()
        doc.pending_asset_id = None
        canvas.editor_state.active_tool = "paint"
        _render._draw_tool_preview(canvas, doc, 16, 16, 1.0)
        mock_pr.draw_texture_pro.assert_called_once()

        # Erase preview
        mock_pr.reset_mock()
        canvas.editor_state.active_tool = "erase"
        _render._draw_tool_preview(canvas, doc, 16, 16, 1.0)
        assert mock_pr.draw_rectangle_lines_ex.called

        # Hidden when imgui wants mouse
        mock_pr.reset_mock()
        doc.selected_tiles_rect = None
        canvas.imgui_wants_mouse = True
        _render._draw_tool_preview(canvas, doc, 16, 16, 1.0)
        mock_pr.draw_rectangle_lines_ex.assert_not_called()
