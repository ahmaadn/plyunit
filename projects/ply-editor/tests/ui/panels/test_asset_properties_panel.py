"""Flow-oriented unit tests for AssetProperties panel."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

from imgui_bundle import imgui

EDITOR_ROOT = Path(__file__).resolve().parents[3]
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

import plyunit  # noqa: E402
from scripts.core import events  # noqa: E402
from dataclasses import dataclass
from scripts.core.models.document import DocumentKind  # noqa: E402
from scripts.core.models.asset_document import (  # noqa: E402
    GridParams,
    ImageDocument,
)
from scripts.core.models.texture_params import (  # noqa: E402
    TEXTURE_FILTER_OPTIONS,
    TEXTURE_WRAP_OPTIONS,
    TextureParams,
)
from scripts.core.models.ui import StatusType  # noqa: E402
from scripts.services.history import HistoryService  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402
from scripts.ui.panels.asset_properties import (  # noqa: E402
    AssetProperties,
    _color_to_floats,
    _enum_option_index,
    _floats_to_color,
)


@dataclass
class _RegionStub:
    texture_id: str
    source_rect: tuple[int, int, int, int]


def _new_ctx():
    ctx = imgui.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(800.0, 900.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    io.fonts.add_font_default()
    return ctx


def _make_doc(
    tmp_path: Path,
    *,
    asset_id: str = "player",
    asset_type: str = "image",
    regions: list[_RegionStub] | None = None,
) -> ImageDocument:
    img_path = tmp_path / f"{asset_id}.png"
    img_path.write_bytes(b"fake")
    doc = ImageDocument(
        kind=DocumentKind.IMAGE,
        asset_id=asset_id,
        asset_name="Player",
        asset_type=asset_type,  # type: ignore[arg-type]
        image_path=img_path,
        texture_property=TextureParams(),
        grid=GridParams(cell_width=16, cell_height=16),
        _regions=list(regions or []),
    )
    return doc


def _make_assets(*, existing_ids: set[str] | None = None) -> MagicMock:
    assets = MagicMock()
    ids = set(existing_ids or ())
    assets.is_asset_id_exists.side_effect = lambda aid: aid in ids
    assets.request_change_id.return_value = None
    return assets


def _draw_panel(panel: AssetProperties) -> None:
    imgui.new_frame()
    imgui.set_next_window_size(imgui.ImVec2(400.0, 900.0))
    imgui.begin("asset_props_test")
    panel.draw()
    imgui.end()
    imgui.render()


def test_color_and_enum_helpers() -> None:
    assert _enum_option_index(int(TEXTURE_FILTER_OPTIONS[-1][1]), TEXTURE_FILTER_OPTIONS) == (
        len(TEXTURE_FILTER_OPTIONS) - 1
    )
    assert _enum_option_index(-99999, TEXTURE_FILTER_OPTIONS) == 0

    floats = _color_to_floats((0, 128, 255, 64))
    assert floats[0] == 0.0
    assert floats[2] == 1.0
    assert _floats_to_color(floats) == (0, 128, 255, 64)
    assert _floats_to_color((-1.0, 2.0, 0.5, 0.0)) == (0, 255, 128, 0)


def test_empty_workspace_renders_placeholder_and_resets_state(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    bus = plyunit.EventBus()
    hist = HistoryService(project=proj)
    panel = AssetProperties(proj, bus, assets=_make_assets(), history=hist)

    ctx = _new_ctx()
    try:
        panel.status = "old status"
        _draw_panel(panel)
        assert panel.document is None
        assert panel.status == "old status"  # already bound to None

        doc = _make_doc(tmp_path)
        proj.workspace.add(doc)
        _draw_panel(panel)
        assert panel.document is doc
        assert panel.status == ""  # reset on doc switch
        assert panel._id_text == "player"
    finally:
        imgui.destroy_context(ctx)


def test_header_asset_id_validation_change_and_display_name(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    doc = _make_doc(tmp_path, asset_id="hero")
    proj.workspace.add(doc)
    bus = plyunit.EventBus()
    hist = HistoryService(project=proj)
    assets = _make_assets(existing_ids={"taken"})
    panel = AssetProperties(proj, bus, assets=assets, history=hist)

    ctx = _new_ctx()
    try:
        _draw_panel(panel)

        # Empty ID shows error row
        with patch(
            "scripts.ui.panels.asset_properties.imgui.input_text",
            side_effect=[(True, "   "), (False, "Player")],
        ):
            _draw_panel(panel)
        assert panel._id_text == "   "

        # Existing ID shows duplicate error row
        with patch(
            "scripts.ui.panels.asset_properties.imgui.input_text",
            side_effect=[(True, "taken"), (False, "Player")],
        ):
            _draw_panel(panel)
        assert panel._id_text == "taken"

        # Valid new ID needs one frame to clear prior id_error before Apply button renders
        panel._id_text = "hero_v2"
        with patch(
            "scripts.ui.panels.asset_properties.imgui.button",
            side_effect=lambda lbl, *_a, **_kw: lbl == "Apply Asset ID",
        ):
            _draw_panel(panel)
        assert panel._confirm._pending is not None

        # Execute direct rename via _change_asset_id
        panel._change_asset_id(doc, "hero_v2")
        assert doc.asset_id == "hero_v2"
        assert panel._id_text == "hero_v2"
        assert panel._last_asset_id == "hero_v2"
        assert "hero_v2" in proj.ui.status_msg

        # Rename failure sets ERROR status and keeps old id
        assets.request_change_id.side_effect = RuntimeError("disk locked")
        panel._change_asset_id(doc, "hero_v3")
        assert doc.asset_id == "hero_v2"
        assert proj.ui.status_type is StatusType.ERROR

        # External doc.asset_id change syncs _id_text when not editing
        doc.asset_id = "hero_ext"
        panel._id_editing = False
        _draw_panel(panel)
        assert panel._id_text == "hero_ext"
        assert panel._last_asset_id == "hero_ext"

        # Display name commit on deactivate after edit
        with (
            patch(
                "scripts.ui.panels.asset_properties.imgui.input_text",
                side_effect=[(False, "hero_ext"), (True, "New Hero Name")],
            ),
            patch(
                "scripts.ui.panels.asset_properties.imgui.is_item_deactivated_after_edit",
                return_value=True,
            ),
        ):
            _draw_panel(panel)
        assert doc.asset_name == "New Hero Name"
    finally:
        imgui.destroy_context(ctx)


def test_type_switch_image_and_spritesheet_with_backup(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    doc = _make_doc(tmp_path, asset_type="image")
    proj.workspace.add(doc)
    bus = plyunit.EventBus()
    hist = HistoryService(project=proj)
    selected_regions: list[int] = []
    bus.subscribe(events.REGION_SELECTED, lambda idx: selected_regions.append(idx))
    panel = AssetProperties(proj, bus, assets=_make_assets(), history=hist)

    ctx = _new_ctx()
    try:
        # Standalone -> Spritesheet (no backup)
        with patch(
            "scripts.ui.panels.asset_properties.imgui.radio_button",
            side_effect=lambda lbl, _active: lbl == "Spritesheet",
        ):
            _draw_panel(panel)
        assert doc.is_spritesheet
        assert "Click a grid cell" in panel.status

        # Spritesheet (no regions) -> Standalone directly
        with patch(
            "scripts.ui.panels.asset_properties.imgui.radio_button",
            side_effect=lambda lbl, _active: lbl == "Standalone image",
        ):
            _draw_panel(panel)
        assert not doc.is_spritesheet
        assert selected_regions[-1] == -1

        # Add a region, switch back to spritesheet, then try converting -> opens confirm
        doc.asset_type = "spritesheet"
        doc.regions.append(_RegionStub(texture_id="idle_0", source_rect=(0, 0, 16, 16)))
        with patch(
            "scripts.ui.panels.asset_properties.imgui.radio_button",
            side_effect=lambda lbl, _active: lbl == "Standalone image",
        ):
            _draw_panel(panel)
        assert doc.is_spritesheet
        assert panel._confirm._pending is not None

        # Run confirm action -> converts and keeps backup note
        panel._convert_to_image(doc)
        assert not doc.is_spritesheet
        assert "backup" in panel.status.lower()

        # Idempotent guard when already image
        panel._convert_to_image(doc)
        assert not doc.is_spritesheet

        # Switch back to spritesheet restores region from backup
        with patch(
            "scripts.ui.panels.asset_properties.imgui.radio_button",
            side_effect=lambda lbl, _active: lbl == "Spritesheet",
        ):
            _draw_panel(panel)
        assert doc.is_spritesheet
        if doc.regions:
            assert "Restored" in panel.status
    finally:
        imgui.destroy_context(ctx)


def test_grid_editing_publishes_updated_params(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    doc = _make_doc(tmp_path, asset_type="spritesheet")
    proj.workspace.add(doc)
    bus = plyunit.EventBus()
    hist = HistoryService(project=proj)
    emitted: list[GridParams] = []
    bus.subscribe(events.ASSET_GRID_CHANGE_REQUESTED, lambda g: emitted.append(g))
    panel = AssetProperties(proj, bus, assets=_make_assets(), history=hist)

    ctx = _new_ctx()
    try:
        with (
            patch(
                "scripts.ui.panels.asset_properties.imgui.input_int2",
                side_effect=[
                    (True, [0, 32]),  # cell_width/height clamped to >= 1
                    (True, [2, 3]),  # offset
                    (True, [1, 4]),  # spacing
                    (True, [5, 6]),  # margin
                ],
            ),
            patch(
                "scripts.ui.panels.asset_properties.imgui.checkbox",
                side_effect=lambda lbl, _v: (lbl == "Snap to grid", True),
            ),
        ):
            _draw_panel(panel)

        assert len(emitted) == 1
        g = emitted[0]
        assert (g.cell_width, g.cell_height) == (1, 32)
        assert (g.offset_x, g.offset_y) == (2, 3)
        assert (g.spacing_x, g.spacing_y) == (1, 4)
        assert (g.margin_x, g.margin_y) == (5, 6)
        assert g.snap is True
    finally:
        imgui.destroy_context(ctx)


def test_texture_properties_preview_apply_revert_and_defaults(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    doc = _make_doc(tmp_path)
    proj.workspace.add(doc)
    bus = plyunit.EventBus()
    hist = HistoryService(project=proj)
    previews: list[TextureParams] = []
    applied: list[TextureParams] = []
    cleared: list[bool] = []
    bus.subscribe(events.ASSET_TEXTURE_PREVIEW_REQUESTED, lambda p: previews.append(p))
    bus.subscribe(events.ASSET_TEXTURE_APPLY_REQUESTED, lambda p: applied.append(p))
    bus.subscribe(events.ASSET_TEXTURE_PREVIEW_CLEARED, lambda: cleared.append(True))
    panel = AssetProperties(proj, bus, assets=_make_assets(), history=hist)

    ctx = _new_ctx()
    try:
        # Edit filter, wrap, mipmap, srgb, premultiply, color_key
        with (
            patch(
                "scripts.ui.panels.asset_properties.imgui.combo",
                side_effect=[
                    (True, len(TEXTURE_FILTER_OPTIONS) - 1),
                    (True, len(TEXTURE_WRAP_OPTIONS) - 1),
                ],
            ),
            patch(
                "scripts.ui.panels.asset_properties.imgui.checkbox",
                side_effect=[
                    (True, True),   # mipmap
                    (True, True),   # srgb
                    (True, True),   # premultiply
                ],
            ),
            patch(
                "scripts.ui.panels.asset_properties.imgui.color_edit4",
                return_value=(True, [1.0, 0.0, 0.5, 1.0]),
            ),
        ):
            _draw_panel(panel)

        assert len(previews) == 1
        assert previews[0].mipmap is True
        assert previews[0].srgb is True
        assert previews[0].premultiply_alpha is True
        assert previews[0].color_key == (255, 0, 128, 255)

        # Apply button publishes apply request
        with patch(
            "scripts.ui.panels.asset_properties.widgets.button",
            side_effect=lambda lbl, **_kw: "Apply" in lbl,
        ):
            _draw_panel(panel)
        assert len(applied) == 1

        # Revert clears preview and restores saved params
        with patch(
            "scripts.ui.panels.asset_properties.widgets.button",
            side_effect=lambda lbl, **_kw: lbl.startswith("Revert"),
        ):
            _draw_panel(panel)
        assert cleared == [True]
        assert panel._texture_draft.matches(doc.texture_property)

        # Defaults button previews defaults when doc has custom params
        doc.texture_property.mipmap = True
        with patch(
            "scripts.ui.panels.asset_properties.widgets.button",
            side_effect=lambda lbl, **_kw: lbl.startswith("Defaults"),
        ):
            _draw_panel(panel)
        assert panel._texture_draft.matches(TextureParams())
        assert len(previews) == 2

        # Status banner dismissal
        panel.status = "Dismiss me"
        with patch(
            "scripts.ui.panels.asset_properties.widgets.status_banner",
            return_value=True,
        ):
            _draw_panel(panel)
        assert panel.status == ""
    finally:
        imgui.destroy_context(ctx)


def test_region_list_select_rename_duplicate_and_delete(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    doc = _make_doc(
        tmp_path,
        asset_type="spritesheet",
        regions=[
            _RegionStub(texture_id="idle_0", source_rect=(0, 0, 16, 16)),
            _RegionStub(texture_id="run_0", source_rect=(16, 0, 16, 16)),
        ],
    )
    doc.selected_region = 0
    proj.workspace.add(doc)
    bus = plyunit.EventBus()
    hist = HistoryService(project=proj)
    selected: list[int] = []
    bus.subscribe(events.REGION_SELECTED, lambda i: selected.append(i))
    panel = AssetProperties(proj, bus, assets=_make_assets(), history=hist)

    ctx = _new_ctx()
    try:
        # Render region list & trigger scroll_here_y
        _draw_panel(panel)
        assert panel._scroll_pending is False

        # Clicking row 1 publishes REGION_SELECTED(1)
        real_selectable = imgui.selectable

        def _click_run(lbl: str, sel: bool = False, flags: int = 0):
            real_selectable(lbl, sel, flags)
            return (lbl.startswith("run_0"), False)

        with patch(
            "scripts.ui.panels.asset_properties.imgui.selectable",
            side_effect=_click_run,
        ):
            _draw_panel(panel)
        assert 1 in selected

        # Clicking Rename starts InlineRename (second row overwrites first in single frame)
        with patch(
            "scripts.ui.panels.asset_properties.imgui.small_button",
            side_effect=lambda lbl: lbl == "Rename",
        ):
            _draw_panel(panel)
        assert panel._rename.active_key is not None
        active_key = panel._rename.active_key
        assert panel._rename.is_editing(active_key)

        # Active rename renders OK/Cancel buttons
        with patch(
            "scripts.ui.panels.asset_properties.imgui.small_button",
            side_effect=lambda lbl: lbl == "Cancel",
        ):
            _draw_panel(panel)
        assert not panel._rename.is_editing(active_key)

        # Direct rename validation: blank / unchanged / duplicate / valid
        panel._apply_rename(doc, 0, "   ")
        assert doc.regions[0].texture_id == "idle_0"
        panel._apply_rename(doc, 0, "idle_0")
        assert doc.regions[0].texture_id == "idle_0"
        panel._apply_rename(doc, 0, "run_0")
        assert "Cannot rename" in panel.status
        assert doc.regions[0].texture_id == "idle_0"
        panel._apply_rename(doc, 0, "walk_0")
        assert doc.regions[0].texture_id == "walk_0"
        assert "renamed" in panel.status

        # Clicking Delete opens confirm modal
        with patch(
            "scripts.ui.panels.asset_properties.imgui.small_button",
            side_effect=lambda lbl: lbl == "Delete",
        ):
            _draw_panel(panel)
        assert panel._confirm._pending is not None

        # Delete out-of-range and valid
        panel._delete_region(doc, 99)
        assert "Could not delete" in panel.status
        panel._delete_region(doc, 0)
        assert len(doc.regions) == 1
        assert doc.regions[0].texture_id == "run_0"
        assert "deleted" in panel.status

        # Stale rename key >= len(regions) is cancelled automatically
        panel._rename.start(5, "ghost")
        _draw_panel(panel)
        assert panel._rename.active_key is None
    finally:
        imgui.destroy_context(ctx)
