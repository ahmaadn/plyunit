"""Headless ImGui smoke tests for map editor panels and widgets."""

from __future__ import annotations

import sys
from pathlib import Path

from unittest.mock import MagicMock

from imgui_bundle import imgui

EDITOR_ROOT = Path(__file__).resolve().parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

import plyunit  # noqa: E402
from scripts.core.models.map_document import (  # noqa: E402
    MapDocument,
    MapObjectModel,
    TilePhysicsModel,
    TilesetEntryModel,
    default_box_shape,
    default_circle_shape,
    default_polygon_shape,
)
from scripts.utils.clipboard import ClipboardService  # noqa: E402
from scripts.core.models.editor_state import EditorStateService  # noqa: E402
from scripts.utils.file_tree import FileTree  # noqa: E402
from scripts.services.history import HistoryService  # noqa: E402
from scripts.services.jobs import JobService  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402
from tests.conftest import make_editor_screen, make_map_canvas  # noqa: E402
from scripts.ui.framework.layout import DockLayout  # noqa: E402
from scripts.ui.menus.edit_menu import draw_edit_menu  # noqa: E402
from scripts.ui.menus.view_menu import draw_view_menu  # noqa: E402
from scripts.ui.panels.asset_browser import AssetBrowserPanel  # noqa: E402
from scripts.ui.panels.map_inspector import MapInspectorPanel  # noqa: E402
from scripts.ui.panels.map_layers import MapLayersPanel  # noqa: E402
from scripts.ui.panels.map_objects import MapObjectsPanel  # noqa: E402
from scripts.ui.panels.status_bar import StatusBar  # noqa: E402
from scripts.ui.panels.tileset_palette import TilesetPalettePanel  # noqa: E402
from scripts.ui.panels.viewport import ViewportPanel  # noqa: E402
from scripts.ui.screens.editor_screen import EditorScreen  # noqa: E402
from scripts.ui.widgets.physics_shape_editor import PhysicsShapeEditor  # noqa: E402


class _FakeTex:
    class _Raw:
        id = 1
        width = 32
        height = 48

    raw_texture = _Raw()
    source_rect = (0, 0, 16, 24)
    width = 32
    height = 48


class _FakeAssets:
    def get_asset(self, aid: str) -> _FakeTex:
        _ = aid
        return _FakeTex()

    def try_get_asset(self, aid: str) -> _FakeTex | None:
        _ = aid
        return _FakeTex()

    def list_texture_ids(self) -> list[str]:
        return ["tex_1", "tex_2"]

    def get_texture_sheet_id(self, aid: str) -> str | None:
        _ = aid
        return None

    def get_config_for(self, aid: str) -> None:
        _ = aid
        return None


class _FakeLoc:
    def one(self, target: str) -> object:
        raise KeyError(target)

    def one_or_none(self, target: str) -> object | None:
        _ = target
        return None

    def group(self, tag: str) -> list[object]:
        _ = tag
        return []


def test_map_panels_and_physics_shape_editor_render_all_modes_headlessly(tmp_path: Path) -> None:
    ctx = imgui.create_context()
    try:
        io = imgui.get_io()
        io.display_size = imgui.ImVec2(1280, 720)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
        io.fonts.add_font_default()

        proj = ProjectService(global_config_path=tmp_path / "settings.json")
        doc = MapDocument.new_empty()
        doc.settings.tile_size = (16, 24)
        doc.tilesets[1] = TilesetEntryModel(
            gid=1,
            asset_id="tex_1",
            physics=TilePhysicsModel(shape=default_box_shape(16, 24)),
        )
        doc.tilesets[2] = TilesetEntryModel(
            gid=2,
            asset_id="tex_2",
            physics=TilePhysicsModel(shape=default_circle_shape(16, 24)),
        )
        doc.tilesets[3] = TilesetEntryModel(
            gid=3,
            asset_id="tex_3",
            physics=TilePhysicsModel(shape=default_polygon_shape(16, 24)),
        )
        # Concave polygon must not crash or mis-fill
        doc.tilesets[4] = TilesetEntryModel(
            gid=4,
            asset_id="tex_4",
            physics=TilePhysicsModel(
                shape={
                    "kind": "polygon",
                    "vertices": [
                        [0.0, 0.0],
                        [16.0, 0.0],
                        [8.0, 8.0],
                        [16.0, 24.0],
                        [0.0, 24.0],
                    ],
                }
            ),
        )
        doc.objects.append(
            MapObjectModel(
                type="spawn",
                world_x=32.0,
                world_y=48.0,
                properties={
                    "hp": 10,
                    "flag": True,
                    "meta": {"a": 1},
                    "name": "hero",
                    "speed": 1.5,
                },
            )
        )
        doc.selected_object_indices = [0]
        proj.workspace.add(doc)

        bus = plyunit.EventBus()
        hist = HistoryService(project=proj)
        estate = EditorStateService()
        assets = _FakeAssets()
        cb = ClipboardService()
        jobs = JobService()
        ft = FileTree()
        layout = DockLayout()

        layers_p = MapLayersPanel(
            project=proj, metadata=MagicMock(), history=hist, bus=bus
        )
        palette_p = TilesetPalettePanel(
            project=proj,
            metadata=MagicMock(),
            assets=assets,  # type: ignore[arg-type]
            history=hist,
            bus=bus,
            editor_state=estate,
        )
        objects_p = MapObjectsPanel(
            project=proj,
            metadata=MagicMock(),
            history=hist,
            bus=bus,
            camera=MagicMock(),
        )
        insp_p = MapInspectorPanel(
            project=proj,
            metadata=MagicMock(),
            history=hist,
            assets=assets,  # type: ignore[arg-type]
            clipboard=cb,
            editor_state=estate,
        )
        vp_p = ViewportPanel(
            project=proj, metadata=MagicMock(), bus=bus, editor_state=estate
        )
        ab_p = AssetBrowserPanel(project=proj, bus=bus, file_tree=ft)
        from scripts.services.logs import LogService
        from scripts.services.play import PlayService
        sb = StatusBar(proj, bus, layout, play_service=PlayService(LogService()), jobs=jobs)
        pse = PhysicsShapeEditor()

        try:
            for gid in (1, 2, 3, 4):
                doc.active_gid = gid
                doc.inspector_context = "tile"
                imgui.new_frame()
                imgui.begin("test")
                layers_p.draw_content()
                palette_p.draw_content()
                objects_p.draw_content()
                insp_p.draw_content()
                vp_p.draw_content()
                ab_p.draw_content()
                pse.draw(
                    gid=gid,
                    physics=doc.tilesets[gid].physics,  # type: ignore[arg-type]
                    tile_size=(16, 24),
                    texture=_FakeTex(),
                )
                imgui.end()
                sb.draw()
                if imgui.begin_main_menu_bar():
                    draw_edit_menu(hist, bus=bus, clipboard=cb, active_map=doc)
                    draw_view_menu(proj, bus, layout, metadata=MagicMock())
                    imgui.end_main_menu_bar()
                imgui.render()

            for ctx_name in ("settings", "layer", "object"):
                doc.inspector_context = ctx_name  # type: ignore[assignment]
                imgui.new_frame()
                imgui.begin("insp")
                insp_p.draw_content()
                imgui.end()
                imgui.render()

            # Empty palette with AssetPickerModal open
            empty_doc = MapDocument.new_empty()
            proj.workspace.add(empty_doc)
            palette_p._picker.open("multi", lambda _ids: None)
            imgui.new_frame()
            imgui.begin("empty_pal")
            palette_p.draw_content()
            imgui.end()
            imgui.render()

            # Full EditorScreen frame on map document
            proj.workspace.activate(0)
            screen = make_editor_screen(
                proj,
                bus,
                assets=assets,  # type: ignore[arg-type]
                history=hist,
                clipboard=cb,
                editor_state=estate,
                jobs=jobs,
                file_tree=ft,
            )
            screen.sync(ft)
            imgui.new_frame()
            screen.draw()
            imgui.render()
        finally:
            jobs.shutdown(wait=False)
    finally:
        imgui.destroy_context(ctx)


def test_map_canvas_reset_reverts_uncommitted_stroke_and_object_drag(tmp_path: Path) -> None:
    from scripts.core.models.map_document import MapObjectModel
    from scripts.services.project import ProjectService  # noqa: E402

    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    doc = MapDocument.new_empty()
    doc.set_tile("1", 0, 0, 2)
    doc.objects.append(MapObjectModel(type="spawn", world_x=10.0, world_y=20.0))
    proj.workspace.add(doc)

    canvas = make_map_canvas()
    canvas.project = proj

    # Simulate an uncommitted paint preview stroke
    doc.set_tile("1", 0, 0, 9)
    canvas._painting_active = True
    canvas._stroke_changes = {("1", 0, 0): (2, 9)}

    # Simulate an uncommitted object drag
    doc.objects[0].world_x = 99.0
    doc.objects[0].world_y = 88.0
    canvas._obj_dragging = True
    canvas._obj_drag_origins = {0: (10.0, 20.0)}

    canvas.reset()

    assert doc.get_tile("1", 0, 0) == 2
    assert (doc.objects[0].world_x, doc.objects[0].world_y) == (10.0, 20.0)
    assert canvas._painting_active is False
    assert canvas._obj_dragging is False


def test_map_inspector_enters_form_rows_for_all_sections(tmp_path: Path) -> None:
    import ast
    from contextlib import contextmanager
    from unittest.mock import patch

    from scripts.ui import widgets

    src_path = EDITOR_ROOT / "scripts" / "ui" / "panels" / "map_inspector.py"
    tree = ast.parse(src_path.read_text(encoding="utf-8"))
    bare_calls = [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Attribute)
        and node.value.func.attr == "form_row"
    ]
    assert bare_calls == [], f"Bare form_row() calls without `with`: {bare_calls}"

    entered_labels: list[str] = []
    real_form_row = widgets.form_row

    @contextmanager
    def _spy_form_row(label: str, *, stretch_width: bool = True):
        entered_labels.append(label)
        with real_form_row(label, stretch_width=stretch_width):
            yield

    ctx = imgui.create_context()
    try:
        io = imgui.get_io()
        io.display_size = imgui.ImVec2(800, 900)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
        io.fonts.add_font_default()

        proj = ProjectService(global_config_path=tmp_path / "settings.json")
        doc = MapDocument.new_empty()
        doc.tilesets[1] = TilesetEntryModel(
            gid=1,
            asset_id="tex_1",
            physics=TilePhysicsModel(shape=default_box_shape(16, 16)),
        )
        doc.active_gid = 1
        doc.objects.append(MapObjectModel(type="spawn", world_x=0.0, world_y=0.0))
        doc.selected_object_indices = [0]
        proj.workspace.add(doc)

        insp = MapInspectorPanel(
            project=proj,
            metadata=MagicMock(),
            history=HistoryService(project=proj),
            assets=_FakeAssets(),  # type: ignore[arg-type]
            clipboard=ClipboardService(),
            editor_state=EditorStateService(),
        )

        with patch.object(widgets, "form_row", _spy_form_row):
            for section in ("settings", "layer", "tile", "object"):
                entered_labels.clear()
                doc.inspector_context = section  # type: ignore[assignment]
                imgui.new_frame()
                imgui.begin(f"insp_{section}")
                insp.draw_content()
                imgui.end()
                imgui.render()
                if section == "settings":
                    assert "Tile Size" in entered_labels
                    assert "Chunk Size" in entered_labels
                    assert "Encoding" in entered_labels
                    assert "Summary" in entered_labels
                    assert "Auto-Clear" in entered_labels
                    assert "Empty Chunks" in entered_labels
                elif section == "layer":
                    assert "Name" in entered_labels
                    assert "Visible" in entered_labels
                    assert "Render Mode" in entered_labels
                elif section == "tile":
                    assert "Offset" in entered_labels
                    assert "Friction" in entered_labels
                elif section == "object":
                    assert "Type" in entered_labels
                    assert "World X" in entered_labels
    finally:
        imgui.destroy_context(ctx)


def test_map_inspector_empty_chunk_controls_render_with_empty_chunks(tmp_path: Path) -> None:
    from scripts.core.models.map_document import ChunkModel

    ctx = imgui.create_context()
    try:
        io = imgui.get_io()
        io.display_size = imgui.ImVec2(800, 900)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
        io.fonts.add_font_default()

        proj = ProjectService(global_config_path=tmp_path / "settings.json")
        proj.project.name = "TestProj"
        proj.project.auto_clear_empty_chunks = True
        doc = MapDocument.new_empty()
        doc.chunks["0,0"] = ChunkModel(chunk_x=0, chunk_y=0, layers={"1": [0] * 256})
        doc.chunks["1,0"] = ChunkModel(chunk_x=1, chunk_y=0, layers={})
        doc.inspector_context = "settings"
        proj.workspace.add(doc)

        hist = HistoryService(project=proj)
        insp = MapInspectorPanel(project=proj, metadata=MagicMock(), history=hist, assets=_FakeAssets(), clipboard=ClipboardService(), editor_state=EditorStateService())  # type: ignore[arg-type]

        imgui.new_frame()
        imgui.begin("insp_empty")
        insp.draw_content()
        imgui.end()
        imgui.render()

        bus = plyunit.EventBus()
        screen = make_editor_screen(
            proj,
            bus,
            assets=_FakeAssets(),  # type: ignore[arg-type]
            history=hist,
            clipboard=ClipboardService(),
            editor_state=EditorStateService(),
            file_tree=FileTree(),
        )
        imgui.new_frame()
        imgui.begin("settings_tab_test")
        screen.settings_panel.draw_content()
        imgui.end()
        imgui.render()
    finally:
        imgui.destroy_context(ctx)


def test_settings_label_fits_and_toggle_reverts_on_save_failure(
    tmp_path: Path,
) -> None:
    from unittest.mock import patch

    from scripts.core.models.map_document import ChunkModel
    from scripts.core.models.ui import StatusType
    from scripts.ui.panels.map_inspector import (
        _SETTINGS_LABEL_EM,
        draw_auto_clear_empty_chunks_toggle,
        draw_clear_empty_chunks_button,
    )

    ctx = imgui.create_context()
    try:
        io = imgui.get_io()
        io.display_size = imgui.ImVec2(800, 900)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
        io.fonts.add_font_default()

        proj = ProjectService(global_config_path=tmp_path / "settings.json")
        proj.open_project(tmp_path)
        assert proj.project.auto_clear_empty_chunks is False

        doc = MapDocument.new_empty()
        doc.chunks["0,0"] = ChunkModel(chunk_x=0, chunk_y=0, layers={"1": [0] * 256})
        hist = HistoryService(project=proj)

        imgui.new_frame()
        imgui.begin("verify_controls")
        col_w = imgui.get_font_size() * _SETTINGS_LABEL_EM
        assert imgui.calc_text_size("Empty Chunks").x <= col_w
        assert imgui.calc_text_size("Auto-Clear").x <= col_w

        # Save failure reverts in-memory flag and sets ERROR status
        with (
            patch(
                "scripts.ui.panels.map_inspector.imgui.checkbox",
                return_value=(True, True),
            ),
            patch.object(proj, "save_project_config", return_value=False),
        ):
            draw_auto_clear_empty_chunks_toggle(proj, id_suffix="test_fail")
        assert proj.project.auto_clear_empty_chunks is False
        assert proj.ui.status_type is StatusType.ERROR

        # Successful toggle persists True and reports INFO status
        with patch(
            "scripts.ui.panels.map_inspector.imgui.checkbox",
            return_value=(True, True),
        ):
            draw_auto_clear_empty_chunks_toggle(proj, id_suffix="test_ok")
        assert proj.project.auto_clear_empty_chunks is True
        assert proj.ui.status_type is StatusType.INFO

        # Manual button click executes undoable ClearEmptyChunksCommand
        with patch(
            "scripts.ui.panels.map_inspector.widgets.button",
            return_value=True,
        ):
            draw_clear_empty_chunks_button(
                doc, project=proj, history=hist, id_suffix="test_clear"
            )
        assert doc.chunks == {}
        assert proj.ui.status_msg == "Cleared 1 empty chunk(s)."
        hist.undo()
        assert list(doc.chunks.keys()) == ["0,0"]

        imgui.end()
        imgui.render()
    finally:
        imgui.destroy_context(ctx)
