"""Flow-oriented unit tests for PhysicsShapeEditor widget."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

from imgui_bundle import imgui

EDITOR_ROOT = Path(__file__).resolve().parents[3]
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.models.map_document import (  # noqa: E402
    TilePhysicsModel,
    default_box_shape,
    default_circle_shape,
    default_polygon_shape,
)
from scripts.ui.widgets.physics_shape_editor import (  # noqa: E402
    PhysicsShapeEditor,
    _polygon_is_convex,
    _polygon_self_intersects,
    _snap_val,
    shape_for_kind,
)
from tests.conftest import FakeTexture  # noqa: E402


def _new_ctx():
    ctx = imgui.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(800.0, 600.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    io.fonts.add_font_default()
    return ctx


def test_geometry_and_snap_helpers() -> None:
    assert _snap_val(3.14159, 0) == 3.14
    assert _snap_val(3.4, 1) == 3.0
    assert _snap_val(3.6, 2) == 4.0
    assert _snap_val(5.0, 4) == 4.0

    # Convex vs concave vs degenerate
    assert _polygon_is_convex([[0, 0], [16, 0], [16, 16], [0, 16]]) is True
    assert _polygon_is_convex([[0, 0], [16, 0], [8, 8], [16, 16], [0, 16]]) is False
    assert _polygon_is_convex([[0, 0], [8, 0]]) is False
    assert _polygon_is_convex([[0, 0], [8, 0], [16, 0]]) is False

    # Self-intersection (bowtie) vs simple
    assert _polygon_self_intersects([[0, 0], [16, 16], [16, 0], [0, 16]]) is True
    assert _polygon_self_intersects([[0, 0], [16, 0], [16, 16], [0, 16]]) is False
    assert _polygon_self_intersects([[0, 0], [16, 0], [8, 16]]) is False

    assert shape_for_kind("circle", 16, 16)["kind"] == "circle"
    assert shape_for_kind("polygon", 16, 16)["kind"] == "polygon"
    assert shape_for_kind("box", 16, 16)["kind"] == "box"


def test_physics_shape_editor_snap_full_tile_and_cancel() -> None:
    editor = PhysicsShapeEditor()
    phys = TilePhysicsModel(
        shape={"kind": "box", "offset": [2.0, 2.0], "size": [10.0, 10.0]}
    )
    tex = FakeTexture(width=16, height=16)

    ctx = _new_ctx()
    try:
        # Click 'Full Tile' snaps back to full tile bounds
        imgui.new_frame()
        imgui.begin("pse_test")
        with patch(
            "scripts.ui.widgets.physics_shape_editor.widgets.button",
            side_effect=lambda lbl, **_kw: lbl == "Full Tile",
        ):
            res = editor.draw(gid=1, physics=phys, tile_size=(16, 16), texture=tex)
        imgui.end()
        imgui.render()
        assert res == default_box_shape(16, 16)

        # Switching GID cancels any active drag state
        editor._begin_drag(1, "move", phys.shape, (4.0, 4.0))
        imgui.new_frame()
        imgui.begin("pse_test")
        editor.draw(gid=2, physics=phys, tile_size=(16, 16), texture=tex)
        imgui.end()
        imgui.render()
        assert editor._drag_gid is None
        assert editor._drag_mode is None

        # Snap button updates snap_px
        imgui.new_frame()
        imgui.begin("pse_test")
        with patch(
            "scripts.ui.widgets.physics_shape_editor.widgets.toggle_icon_button",
            side_effect=lambda _sel, id_suffix="", **_kw: id_suffix == "phys_snap_4",
        ):
            editor.draw(gid=2, physics=phys, tile_size=(16, 16), texture=tex)
        imgui.end()
        imgui.render()
        assert editor.snap_px == 4
    finally:
        imgui.destroy_context(ctx)


def test_physics_shape_editor_drag_commits_box_circle_and_polygon() -> None:
    editor = PhysicsShapeEditor()
    ctx = _new_ctx()
    try:
        # Box move drag -> release commits shifted box
        box_phys = TilePhysicsModel(shape=default_box_shape(16, 16))
        editor._begin_drag(1, "move", box_phys.shape, (4.0, 4.0))
        imgui.new_frame()
        imgui.begin("pse_drag")
        with patch(
            "scripts.ui.widgets.physics_shape_editor.imgui.is_mouse_released",
            return_value=True,
        ):
            res = editor.draw(gid=1, physics=box_phys, tile_size=(16, 16), texture=None)
        imgui.end()
        imgui.render()
        assert res is not None and res["kind"] == "box"
        assert editor._drag_mode is None

        # Box corner resize drag -> release commits
        editor._begin_drag(1, "se", box_phys.shape, (16.0, 16.0))
        imgui.new_frame()
        imgui.begin("pse_drag")
        with patch(
            "scripts.ui.widgets.physics_shape_editor.imgui.is_mouse_released",
            return_value=True,
        ):
            res = editor.draw(gid=1, physics=box_phys, tile_size=(16, 16), texture=None)
        imgui.end()
        imgui.render()
        assert res is not None and res["kind"] == "box"

        # Circle center & radius drag -> release commits
        circ_phys = TilePhysicsModel(shape=default_circle_shape(16, 16))
        editor._begin_drag(2, "circle_radius", circ_phys.shape, (16.0, 8.0))
        imgui.new_frame()
        imgui.begin("pse_drag")
        with patch(
            "scripts.ui.widgets.physics_shape_editor.imgui.is_mouse_released",
            return_value=True,
        ):
            res = editor.draw(gid=2, physics=circ_phys, tile_size=(16, 16), texture=None)
        imgui.end()
        imgui.render()
        assert res is not None and res["kind"] == "circle"

        # Polygon self-intersecting hint & vertex drag commit
        poly_phys = TilePhysicsModel(
            shape={"kind": "polygon", "vertices": [[0.0, 0.0], [16.0, 16.0], [16.0, 0.0], [0.0, 16.0]]}
        )
        editor._begin_drag(3, "poly_vert", poly_phys.shape, (0.0, 0.0), vertex_index=0)
        imgui.new_frame()
        imgui.begin("pse_drag")
        with patch(
            "scripts.ui.widgets.physics_shape_editor.imgui.is_mouse_released",
            return_value=True,
        ):
            res = editor.draw(gid=3, physics=poly_phys, tile_size=(16, 16), texture=None)
        imgui.end()
        imgui.render()
        assert res is not None and res["kind"] == "polygon"

        # Normal polygon renders cleanly with convex hint
        normal_poly = TilePhysicsModel(shape=default_polygon_shape(16, 16))
        imgui.new_frame()
        imgui.begin("pse_drag")
        editor.draw(gid=4, physics=normal_poly, tile_size=(16, 16), texture=None)
        imgui.end()
        imgui.render()
    finally:
        imgui.destroy_context(ctx)
