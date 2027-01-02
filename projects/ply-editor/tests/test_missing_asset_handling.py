"""Regression tests for missing-asset handling and log deduplication."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

EDITOR_ROOT = Path(__file__).resolve().parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.models.map_document import (  # noqa: E402
    MapDocument,
    TilesetEntryModel,
)
from tests.conftest import (  # noqa: E402
    make_animation_canvas,
    make_image_canvas,
    make_map_canvas,
)
from scripts.canvases.image_canvas import ImageCanvas  # noqa: E402
from scripts.canvases.map_canvas import MapCanvas  # noqa: E402
from scripts.services.assets import AssetService  # noqa: E402


def _make_map_with_missing_tiles() -> MapDocument:
    doc = MapDocument.new_empty()
    doc.tilesets[1] = TilesetEntryModel(gid=1, asset_id="Water_C")
    layer_id = next(iter(doc.layers))
    # Fill 32 tiles with the same missing GID
    for gx in range(32):
        doc.set_tile(layer_id, gx, 0, 1)
    return doc


def test_map_canvas_resolves_missing_gid_once_per_frame_without_spam(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    import scripts.canvases.map_canvas as map_canvas_mod
    import scripts.canvases.map_canvas._chunk_cache as map_chunk_cache_mod

    assets = AssetService(tmp_path)
    doc = _make_map_with_missing_tiles()

    from types import SimpleNamespace

    draw_rect = MagicMock()
    draw_line = MagicMock()
    draw_tex_pro = MagicMock()
    gen_image_color = MagicMock(return_value=SimpleNamespace(kind="img"))
    load_tex_from_img = MagicMock(return_value=SimpleNamespace(width=16, height=16))
    unload_image = MagicMock()
    unload_texture = MagicMock()
    fake_pr = SimpleNamespace(
        draw_rectangle=draw_rect,
        draw_line=draw_line,
        draw_texture_pro=draw_tex_pro,
        draw_rectangle_lines_ex=MagicMock(),
        rl_set_texture=MagicMock(),
        gen_image_color=gen_image_color,
        image_draw_rectangle_lines=MagicMock(),
        image_draw_line=MagicMock(),
        load_texture_from_image=load_tex_from_img,
        unload_image=unload_image,
        unload_texture=unload_texture,
        set_texture_filter=MagicMock(),
        unload_render_texture=MagicMock(),
        Color=lambda r, g, b, a: SimpleNamespace(r=r, g=g, b=b, a=a),
        Rectangle=lambda x, y, w, h: (x, y, w, h),
        Vector2=lambda x, y: (x, y),
    )
    import scripts.canvases.map_canvas._render as map_render_mod
    monkeypatch.setattr(map_render_mod, "pr", fake_pr)
    monkeypatch.setattr(map_chunk_cache_mod, "pr", fake_pr)

    canvas = make_map_canvas()
    canvas.assets = assets
    cam = MagicMock()
    cam.get_view_rect.return_value = (-64.0, -64.0, 512.0, 512.0)
    cam.effective_zoom.return_value = 1.0
    canvas.camera = cam
    canvas.grid = MagicMock()
    monkeypatch.setattr(MapCanvas, "active_tool", property(lambda _self: "paint"))
    canvas.hovered_cell = (2, 2)
    canvas.imgui_wants_mouse = False
    doc.active_gid = 1
    canvas._grid_toggles = MagicMock(return_value=None)  # type: ignore[method-assign]
    monkeypatch.setattr(MapCanvas, "document", property(lambda _self: doc))

    try_get_spy = MagicMock(wraps=assets.try_get_asset)
    monkeypatch.setattr(assets, "try_get_asset", try_get_spy)

    caplog.set_level("WARNING")
    # Render 3 frames with 32 tiles + hover preview referencing missing 'Water_C'.
    for _ in range(3):
        canvas._draw_map(MagicMock())

    # 1 lookup per GID per frame, reusing gid_textures for hover preview.
    assert try_get_spy.call_count == 3
    try_get_spy.assert_called_with("Water_C")

    # Only 1 WARNING logged across all frames, zero ERROR logs
    water_records = [r for r in caplog.records if "Water_C" in r.message]
    assert len(water_records) == 1
    assert water_records[0].levelname == "WARNING"
    assert all(r.levelname != "ERROR" for r in caplog.records)

    # Single lazy placeholder texture drawn for 32 tiles + 1 hover preview/frame.
    assert gen_image_color.call_count == 1
    assert load_tex_from_img.call_count == 1
    assert unload_image.call_count == 1
    assert draw_line.call_count == 0
    assert draw_tex_pro.call_count == 33 * 3

    canvas.on_detach(None)
    assert unload_texture.call_count == 1


def test_image_canvas_missing_asset_submits_placeholder_and_warns_once(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    import scripts.canvases.image_canvas.service as image_canvas_mod
    from scripts.services.project import ProjectService

    assets = AssetService(tmp_path)
    doc = MagicMock()
    doc.asset_id = "Deleted_Sprite"

    draw_text = MagicMock()
    fake_pr = SimpleNamespace(
        rl_set_texture=MagicMock(),
        measure_text=lambda _text, _size: 100,
        Rectangle=lambda x, y, w, h: (x, y, w, h),
        draw_rectangle_rec=MagicMock(),
        draw_rectangle_lines_ex=MagicMock(),
        draw_text=draw_text,
        Color=lambda r, g, b, a: (r, g, b, a),
    )
    import scripts.canvases._canvas_input as canvas_input_mod

    monkeypatch.setattr(image_canvas_mod, "pr", fake_pr)
    monkeypatch.setattr(canvas_input_mod, "pr", fake_pr)

    canvas = make_image_canvas()
    canvas.assets = assets
    canvas.project = ProjectService(global_config_path=tmp_path / "settings.json")
    monkeypatch.setattr(ImageCanvas, "document", property(lambda _self: doc))

    renderer = MagicMock()
    caplog.set_level("WARNING")
    for _ in range(4):
        assert canvas.image_size() is None
        canvas.render_submit(renderer)

    # Directly invoke the submitted custom draw callback to catch runtime errors
    canvas._draw_missing_asset(MagicMock())
    draw_text.assert_called_once()
    assert draw_text.call_args.args[0] == "Missing: Deleted_Sprite"

    assert renderer.render_sprite.call_count == 0
    assert renderer.render_custom.call_count == 4
    records = [r for r in caplog.records if "Deleted_Sprite" in r.message]
    assert len(records) == 1
    assert records[0].levelname == "WARNING"


def test_animation_canvas_missing_frame_warns_once(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    from scripts.core.models.animation_document import (
        AnimationClipEntry,
        AnimationFrameEntry,
    )

    assets = AssetService(tmp_path)
    canvas = make_animation_canvas()
    canvas.assets = assets

    clip = AnimationClipEntry(name="idle")
    frame = AnimationFrameEntry(asset_id="Missing_Frame")

    caplog.set_level("WARNING")
    for _ in range(5):
        tex, src, w, h = canvas._resolve_frame_draw_info(clip, frame)
        assert tex is None
        assert src == (0.0, 0.0, 64.0, 64.0)
        assert (w, h) == (64.0, 64.0)

    records = [r for r in caplog.records if "Missing_Frame" in r.message]
    assert len(records) == 1
    assert records[0].levelname == "WARNING"


def test_imgui_panels_and_picker_render_missing_asset_without_spam(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    from imgui_bundle import imgui

    from scripts.core.models.map_document import TilePhysicsModel, default_box_shape
    from scripts.services.project import ProjectService
    from scripts.ui.modals.asset_picker import AssetPickerModal
    from scripts.ui.panels.map_inspector import MapInspectorPanel
    from scripts.ui.panels.tileset_palette import TilesetPalettePanel

    class _FakeLoc:
        def one(self, target: str) -> object:
            raise KeyError(target)

        def one_or_none(self, target: str) -> object | None:
            _ = target
            return None

        def group(self, tag: str) -> list[object]:
            _ = tag
            return []

    ctx = imgui.create_context()
    try:
        io = imgui.get_io()
        io.display_size = imgui.ImVec2(1280, 720)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
        io.fonts.add_font_default()

        assets = AssetService(tmp_path)
        proj = ProjectService(global_config_path=tmp_path / "settings.json")
        doc = MapDocument.new_empty()
        doc.tilesets[1] = TilesetEntryModel(
            gid=1,
            asset_id="Water_C",
            physics=TilePhysicsModel(shape=default_box_shape(16, 16)),
        )
        doc.active_gid = 1
        doc.inspector_context = "tile"
        proj.workspace.add(doc)

        import plyunit
        from scripts.core.models.editor_state import EditorStateService
        from scripts.services.history import HistoryService

        bus = plyunit.EventBus()
        history = HistoryService(project=proj)
        estate = EditorStateService()
        palette = TilesetPalettePanel(
            project=proj,
            metadata=MagicMock(),
            assets=assets,
            history=history,
            bus=bus,
            editor_state=estate,
        )
        from scripts.utils.clipboard import ClipboardService
        inspector = MapInspectorPanel(project=proj, metadata=MagicMock(), history=history, assets=assets, clipboard=ClipboardService(), editor_state=EditorStateService())
        picker = AssetPickerModal("MissingPicker", assets=assets)

        caplog.set_level("WARNING")
        for _ in range(3):
            imgui.new_frame()
            imgui.begin("missing_test")
            palette.draw_content()
            inspector.draw_content()
            picker._draw_tile(assets, "Water_Picker")
            imgui.end()
            imgui.render()

        for missing_id in ("Water_C", "Water_Picker"):
            matches = [r for r in caplog.records if missing_id in r.message]
            assert len(matches) == 1
            assert matches[0].levelname == "WARNING"
        assert all(r.levelname != "ERROR" for r in caplog.records)
    finally:
        imgui.destroy_context(ctx)


def test_map_inspector_warns_missing_asset_even_without_physics(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    from imgui_bundle import imgui

    import plyunit
    from scripts.core.models.editor_state import EditorStateService
    from scripts.services.history import HistoryService
    from scripts.services.project import ProjectService
    from scripts.ui import widgets
    from scripts.ui.panels.map_inspector import MapInspectorPanel
    from scripts.ui.panels.tileset_palette import TilesetPalettePanel

    class _FakeLoc:
        def one(self, target: str) -> object:
            raise KeyError(target)

        def one_or_none(self, target: str) -> object | None:
            _ = target
            return None

        def group(self, tag: str) -> list[object]:
            _ = tag
            return []

    ctx = imgui.create_context()
    try:
        io = imgui.get_io()
        io.display_size = imgui.ImVec2(1280, 720)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
        io.fonts.add_font_default()

        assets = AssetService(tmp_path)
        proj = ProjectService(global_config_path=tmp_path / "settings.json")
        doc = MapDocument.new_empty()
        # No physics configured (matches Water_C in examples/test_assets/data/test.json)
        doc.tilesets[1] = TilesetEntryModel(gid=1, asset_id="Water_C", physics=None)
        doc.active_gid = 1
        doc.inspector_context = "tile"
        proj.workspace.add(doc)

        err_spy = MagicMock(wraps=widgets.error_text)
        monkeypatch.setattr(widgets, "error_text", err_spy)

        history = HistoryService(project=proj)
        from scripts.utils.clipboard import ClipboardService
        inspector = MapInspectorPanel(project=proj, metadata=MagicMock(), history=history, assets=assets, clipboard=ClipboardService(), editor_state=EditorStateService())

        # Unbound palette must not falsely render missing-asset warning/badge
        # Unbound/empty AssetService must not falsely render missing-asset warning/badge
        unbound_palette = TilesetPalettePanel(
            project=proj,
            metadata=MagicMock(),
            assets=AssetService(tmp_path),
            history=history,
            bus=plyunit.EventBus(),
            editor_state=EditorStateService(),
        )

        caplog.set_level("WARNING")
        imgui.new_frame()
        imgui.begin("inspector_no_phys")
        inspector.draw_content()
        unbound_palette.draw_content()
        imgui.end()
        imgui.render()

        assert any(
            call.args and "Missing asset_id: 'Water_C'" in call.args[0]
            for call in err_spy.call_args_list
        )
        # Each distinct AssetService warns once for 'Water_C'
        matches = [r for r in caplog.records if "Water_C" in r.message]
        assert len(matches) == 2
        assert matches[0].levelname == "WARNING"
    finally:
        imgui.destroy_context(ctx)


def test_animation_panels_render_missing_frames_without_spam(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    from imgui_bundle import imgui

    import plyunit
    from scripts.core.models.animation_document import (
        AnimationClipEntry,
        AnimationDocument,
        AnimationFrameEntry,
    )
    from scripts.services.history import HistoryService
    from scripts.services.project import ProjectService
    from scripts.ui.panels.animation_properties import AnimationProperties
    from scripts.ui.panels.animation_timeline import AnimationTimeline

    ctx = imgui.create_context()
    try:
        io = imgui.get_io()
        io.display_size = imgui.ImVec2(1280, 720)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
        io.fonts.add_font_default()

        assets = AssetService(tmp_path)
        proj = ProjectService(global_config_path=tmp_path / "settings.json")
        bus = plyunit.EventBus()
        history = HistoryService(project=proj)

        from scripts.core.models.document import DocumentKind

        doc = AnimationDocument(
            kind=DocumentKind.ANIMATION,
            file_path=tmp_path / "anim.json",
            clips={
                "idle": AnimationClipEntry(
                    name="idle",
                    frames=[
                        AnimationFrameEntry(asset_id="Anim_Missing_0"),
                        AnimationFrameEntry(asset_id="Anim_Missing_0"),
                    ],
                )
            },
            active_clip_name="idle",
            selected_frame_index=0,
        )
        proj.workspace.add(doc)

        timeline = AnimationTimeline(
            proj, bus, metadata=MagicMock(), assets=assets, history=history
        )
        props = AnimationProperties(
            proj, bus, metadata=MagicMock(), assets=assets, history=history
        )

        caplog.set_level("WARNING")
        for _ in range(3):
            imgui.new_frame()
            imgui.begin("anim_missing_test")
            timeline.draw()
            props.draw()
            imgui.end()
            imgui.render()

        matches = [r for r in caplog.records if "Anim_Missing_0" in r.message]
        assert len(matches) == 1
        assert matches[0].levelname == "WARNING"
        assert all(r.levelname != "ERROR" for r in caplog.records)
    finally:
        imgui.destroy_context(ctx)
