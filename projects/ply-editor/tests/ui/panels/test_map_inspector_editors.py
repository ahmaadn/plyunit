"""Flow-oriented unit tests for _map_inspector_editors helpers."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

from imgui_bundle import imgui

EDITOR_ROOT = Path(__file__).resolve().parents[3]
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.models.editor_state import EditorStateService  # noqa: E402
from scripts.core.models.map_document import (  # noqa: E402
    MapDocument,
    MapObjectModel,
    TilePhysicsModel,
    TilesetEntryModel,
    default_box_shape,
    default_circle_shape,
    default_polygon_shape,
)
from scripts.services.history import HistoryService  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402
from scripts.ui.panels._map_inspector_editors import (  # noqa: E402
    _default_for_type,
    _draw_object_section,
    _draw_pending_tile_section,
    _draw_tile_physics_section,
    _prop_type_name,
)
from scripts.ui.panels.map_inspector import MapInspectorPanel  # noqa: E402
from scripts.utils.clipboard import ClipboardService  # noqa: E402
from tests.conftest import FakeTexture  # noqa: E402


def _new_ctx():
    ctx = imgui.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(800.0, 900.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    io.fonts.add_font_default()
    return ctx


def _make_panel(tmp_path: Path, *, tex: FakeTexture | None = None) -> tuple[MapInspectorPanel, ProjectService, HistoryService]:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    hist = HistoryService(project=proj)
    assets = MagicMock()
    assets.try_get_asset.return_value = tex
    panel = MapInspectorPanel(
        project=proj,
        metadata=MagicMock(),
        history=hist,
        assets=assets,
        clipboard=ClipboardService(),
        editor_state=EditorStateService(),
    )
    return panel, proj, hist


def _draw(fn) -> None:
    imgui.new_frame()
    imgui.begin("editors_test")
    fn()
    imgui.end()
    imgui.render()


def test_prop_type_name_and_defaults() -> None:
    assert _prop_type_name(True) == "bool"
    assert _prop_type_name(5) == "int"
    assert _prop_type_name(1.5) == "float"
    assert _prop_type_name("hi") == "str"
    assert _prop_type_name({"a": 1}) == "json"
    assert _prop_type_name([1, 2]) == "json"

    assert _default_for_type("int") == 0
    assert _default_for_type("float") == 0.0
    assert _default_for_type("bool") is False
    assert _default_for_type("json") == {}
    assert _default_for_type("str") == ""


def test_tile_physics_enable_disable_shape_switch_and_props(tmp_path: Path) -> None:
    panel, proj, hist = _make_panel(tmp_path, tex=None)  # triggers missing asset path
    doc = MapDocument.new_empty()
    doc.inspector_context = "tile"
    doc.tilesets[1] = TilesetEntryModel(gid=1, asset_id="missing_tex", physics=None)
    doc.active_gid = 1
    proj.workspace.add(doc)

    ctx = _new_ctx()
    try:
        # Enable collision on tile without physics
        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.checkbox",
            side_effect=lambda lbl, _v: (lbl == "Enable Collision", True),
        ):
            _draw(lambda: _draw_tile_physics_section(panel, doc))
        assert doc.tilesets[1].physics is not None
        assert doc.tilesets[1].physics.shape["kind"] == "box"

        # Switch shape from box -> circle
        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.combo",
            return_value=(True, 1),
        ):
            _draw(lambda: _draw_tile_physics_section(panel, doc))
        assert doc.tilesets[1].physics.shape["kind"] == "circle"

        # Edit circle offset, radius, layer, mask, one-way, friction, restitution individually
        # (phys local is cloned once per frame in _draw_tile_physics_section)
        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.input_float2",
            side_effect=lambda lbl, val: (lbl == "##circ_off", [3.0, 4.0] if lbl == "##circ_off" else val),
        ):
            _draw(lambda: _draw_tile_physics_section(panel, doc))
        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.input_float",
            side_effect=lambda lbl, val: (lbl == "##circ_rad", 0.1 if lbl == "##circ_rad" else val),
        ):
            _draw(lambda: _draw_tile_physics_section(panel, doc))
        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.input_int",
            side_effect=lambda lbl, val: (lbl == "##phys_layer", 2 if lbl == "##phys_layer" else val),
        ):
            _draw(lambda: _draw_tile_physics_section(panel, doc))
        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.input_int",
            side_effect=lambda lbl, val: (lbl == "##phys_mask", 7 if lbl == "##phys_mask" else val),
        ):
            _draw(lambda: _draw_tile_physics_section(panel, doc))
        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.checkbox",
            side_effect=lambda lbl, _v: (lbl == "##phys_oneway", True),
        ):
            _draw(lambda: _draw_tile_physics_section(panel, doc))
        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.slider_float",
            side_effect=lambda lbl, val, *_a: (lbl == "##phys_friction", 1.25 if lbl == "##phys_friction" else val),
        ):
            _draw(lambda: _draw_tile_physics_section(panel, doc))
        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.slider_float",
            side_effect=lambda lbl, val, *_a: (lbl == "##phys_restitution", 0.5 if lbl == "##phys_restitution" else val),
        ):
            _draw(lambda: _draw_tile_physics_section(panel, doc))
        phys = doc.tilesets[1].physics
        assert phys.shape["offset"] == [3.0, 4.0]
        assert phys.shape["radius"] == 0.5
        assert phys.layer == 2
        assert phys.mask == 7
        assert phys.is_one_way is True
        assert phys.friction == 1.25
        assert phys.restitution == 0.5

        # Edit box offset/size individually
        phys.shape = default_box_shape(16, 16)
        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.input_float2",
            side_effect=lambda lbl, val: (lbl == "##box_off", [1.0, 2.0] if lbl == "##box_off" else val),
        ):
            _draw(lambda: _draw_tile_physics_section(panel, doc))
        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.input_float2",
            side_effect=lambda lbl, val: (lbl == "##box_sz", [0.1, 10.0] if lbl == "##box_sz" else val),
        ):
            _draw(lambda: _draw_tile_physics_section(panel, doc))
        assert doc.tilesets[1].physics.shape["offset"] == [1.0, 2.0]
        assert doc.tilesets[1].physics.shape["size"] == [0.5, 10.0]

        # Edit polygon: modify vertex 0 and add vertex in separate frames
        # (phys local is cloned once per frame in _draw_tile_physics_section)
        doc.tilesets[1].physics.shape = default_polygon_shape(16, 16)
        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.input_float2",
            side_effect=lambda lbl, val: (lbl == "##poly_v_0", [1.0, 1.0] if lbl == "##poly_v_0" else val),
        ):
            _draw(lambda: _draw_tile_physics_section(panel, doc))
        assert doc.tilesets[1].physics.shape["vertices"][0] == [1.0, 1.0]

        with patch(
            "scripts.ui.panels._map_inspector_editors.widgets.button",
            side_effect=lambda lbl, **_kw: lbl == "+ Add Vertex",
        ):
            _draw(lambda: _draw_tile_physics_section(panel, doc))
        assert len(doc.tilesets[1].physics.shape["vertices"]) >= 4

        # Ensure 4+ vertices then delete vertex 0
        doc.tilesets[1].physics.shape["vertices"] = [
            [0.0, 0.0],
            [16.0, 0.0],
            [16.0, 16.0],
            [0.0, 16.0],
        ]
        with patch(
            "scripts.ui.panels._map_inspector_editors.widgets.button",
            side_effect=lambda lbl, **_kw: lbl == "x##poly_del_0",
        ):
            _draw(lambda: _draw_tile_physics_section(panel, doc))
        assert len(doc.tilesets[1].physics.shape["vertices"]) == 3

        # Shape editor direct return commits Edit Physics Shape command
        with patch.object(
            panel._shape_editor, "draw", return_value=default_circle_shape(16, 16)
        ):
            _draw(lambda: _draw_tile_physics_section(panel, doc))
        assert doc.tilesets[1].physics.shape["kind"] == "circle"
        undone = hist.undo()
        assert undone is not None and undone.label == "Edit Physics Shape"
    finally:
        imgui.destroy_context(ctx)


def test_pending_tile_section_registers_asset(tmp_path: Path) -> None:
    panel, proj, _hist = _make_panel(tmp_path, tex=FakeTexture())
    doc = MapDocument.new_empty()
    doc.inspector_context = "tile"
    doc.active_gid = 0
    doc.pending_asset_id = "new_tile"
    proj.workspace.add(doc)

    ctx = _new_ctx()
    try:
        with patch(
            "scripts.ui.panels._map_inspector_editors.widgets.button",
            return_value=True,
        ):
            _draw(lambda: _draw_pending_tile_section(panel, doc))
        assert doc.pending_asset_id is None
        assert doc.active_gid == 1
        assert doc.tilesets[1].asset_id == "new_tile"

        # Missing texture path renders error text cleanly
        panel._assets.try_get_asset.return_value = None
        doc.active_gid = 0
        doc.pending_asset_id = "gone_tile"
        _draw(lambda: _draw_pending_tile_section(panel, doc))
    finally:
        imgui.destroy_context(ctx)


def test_object_section_properties_rename_types_json_and_remove(tmp_path: Path) -> None:
    panel, proj, _hist = _make_panel(tmp_path)
    doc = MapDocument.new_empty()
    doc.inspector_context = "object"
    doc.objects.append(
        MapObjectModel(
            type="spawn",
            world_x=10.0,
            world_y=20.0,
            properties={
                "flag": True,
                "hp": 10,
                "speed": 1.5,
                "meta": {"a": 1},
                "label": "hero",
            },
        )
    )
    doc.selected_object_indices = [0]
    proj.workspace.add(doc)

    ctx = _new_ctx()
    try:
        # Edit Type, World X, World Y individually (obj is cloned per field in UI)
        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.input_text",
            side_effect=lambda lbl, val, *_a: (lbl == "##obj_type", "enemy" if lbl == "##obj_type" else val),
        ):
            _draw(lambda: _draw_object_section(panel, doc))
        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.input_float",
            side_effect=lambda lbl, val: (lbl == "##obj_wx", 99.0 if lbl == "##obj_wx" else val),
        ):
            _draw(lambda: _draw_object_section(panel, doc))
        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.input_float",
            side_effect=lambda lbl, val: (lbl == "##obj_wy", 88.0 if lbl == "##obj_wy" else val),
        ):
            _draw(lambda: _draw_object_section(panel, doc))
        assert doc.objects[0].type == "enemy"
        assert doc.objects[0].world_x == 99.0
        assert doc.objects[0].world_y == 88.0

        # Invalid JSON records error, valid JSON clears it and updates property
        def _bad_json_input(lbl, val, *_a):
            if val == '{"a": 1}':
                return True, "{bad"
            return False, val

        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.input_text",
            side_effect=_bad_json_input,
        ):
            _draw(lambda: _draw_object_section(panel, doc))
        prop_id = (id(doc), 0, "meta")
        assert prop_id in panel._prop_errors

        def _good_json_input(lbl, val, *_a):
            if val == "{bad":
                return True, '{"b": 2}'
            return False, val

        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.input_text",
            side_effect=_good_json_input,
        ):
            _draw(lambda: _draw_object_section(panel, doc))
        assert prop_id not in panel._prop_errors
        assert doc.objects[0].properties["meta"] == {"b": 2}

        # Rename property key 'label' -> 'title'
        def _rename_input(lbl, val, *_a):
            if lbl == "##pkey" and val == "label":
                return True, "title"
            return False, val

        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.input_text",
            side_effect=_rename_input,
        ):
            _draw(lambda: _draw_object_section(panel, doc))
        assert "title" in doc.objects[0].properties
        assert "label" not in doc.objects[0].properties

        # Add new property
        panel._new_prop_key = "score"
        with patch(
            "scripts.ui.panels._map_inspector_editors.widgets.button",
            side_effect=lambda lbl, **_kw: lbl == "Add",
        ):
            _draw(lambda: _draw_object_section(panel, doc))
        assert doc.objects[0].properties["score"] == ""
        assert panel._new_prop_key == ""

        # Change type of 'score' from str -> int
        with patch(
            "scripts.ui.panels._map_inspector_editors.imgui.combo",
            side_effect=lambda _lbl, cur, _items: (cur == 0, 1),
        ):
            _draw(lambda: _draw_object_section(panel, doc))
        assert doc.objects[0].properties["score"] == 0

        # Remove property 'flag'
        with patch(
            "scripts.ui.panels._map_inspector_editors.widgets.button",
            side_effect=lambda lbl, **kw: lbl == "x" and "flag" in kw.get("tooltip", ""),
        ):
            _draw(lambda: _draw_object_section(panel, doc))
        assert "flag" not in doc.objects[0].properties

        # Out-of-bounds selected index is a no-op
        doc.selected_object_indices = [99]
        _draw(lambda: _draw_object_section(panel, doc))
        doc.selected_object_indices = []
        _draw(lambda: _draw_object_section(panel, doc))
    finally:
        imgui.destroy_context(ctx)
