"""Flow-oriented unit tests for AnimationProperties panel."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

from imgui_bundle import imgui

EDITOR_ROOT = Path(__file__).resolve().parents[3]
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

import plyunit  # noqa: E402
from scripts.core.models.asset_document import GridParams  # noqa: E402
from scripts.core.models.document import DocumentKind  # noqa: E402
from scripts.core.models.animation_document import (  # noqa: E402
    AnimationClipEntry,
    AnimationDocument,
    AnimationFrameEntry,
)
from scripts.services.history import HistoryService  # noqa: E402
from scripts.services.metadata import MetadataService  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402
from scripts.ui.panels.animation_properties import (  # noqa: E402
    AnimationProperties,
    _rect4i_editor,
)
from tests.conftest import FakeTexture  # noqa: E402


def _new_ctx():
    ctx = imgui.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(800.0, 900.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    io.fonts.add_font_default()
    return ctx


def _make_doc() -> AnimationDocument:
    clip = AnimationClipEntry(
        name="idle",
        loop=True,
        paused=False,
        speed=1.0,
        default_duration=0.1,
        frames=[
            AnimationFrameEntry(asset_id="hero:idle_0"),
            AnimationFrameEntry(asset_id="hero:idle_1", duration=0.2, source_rect=(0, 0, 16, 16)),
        ],
    )
    doc = AnimationDocument(kind=DocumentKind.ANIMATION, clips={"idle": clip}, active_clip_name="idle", selected_frame_index=0)
    return doc


def _draw_panel(panel: AnimationProperties) -> None:
    imgui.new_frame()
    imgui.begin("anim_props_test")
    panel.draw()
    imgui.end()
    imgui.render()


def test_rect4i_editor_clamps_width_and_height() -> None:
    ctx = _new_ctx()
    try:
        imgui.new_frame()
        imgui.begin("rect4i")
        with patch(
            "scripts.ui.panels.animation_properties.imgui.input_int",
            side_effect=[(True, -5), (True, 10), (True, 0), (True, -2)],
        ):
            changed, rect, _act, _deact = _rect4i_editor("test", (0, 0, 16, 16))
        imgui.end()
        imgui.render()
        assert changed is True
        assert rect == (-5, 10, 1, 1)
    finally:
        imgui.destroy_context(ctx)


def test_animation_properties_empty_and_non_anim_doc(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    hist = HistoryService(project=proj)
    assets = MagicMock()
    assets.try_get_asset.return_value = None
    panel = AnimationProperties(
        proj,
        plyunit.EventBus(),
        metadata=MetadataService(project=proj),
        assets=assets,
        history=hist,
    )

    ctx = _new_ctx()
    try:
        _draw_panel(panel)  # no active doc -> returns early
        assert panel._last_doc_id is None
    finally:
        imgui.destroy_context(ctx)


def test_animation_file_group_and_clip_crud(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    doc = _make_doc()
    proj.workspace.add(doc)
    hist = HistoryService(project=proj)
    assets = MagicMock()
    assets.try_get_asset.return_value = FakeTexture(width=64, height=32, source_rect=(0, 0, 16, 16))
    panel = AnimationProperties(
        proj,
        plyunit.EventBus(),
        metadata=MetadataService(project=proj),
        assets=assets,
        history=hist,
    )

    ctx = _new_ctx()
    try:
        # Edit animation group
        with patch(
            "scripts.ui.panels.animation_properties.imgui.input_text",
            side_effect=lambda lbl, val: (lbl == "Group##anim_group", "player" if lbl == "Group##anim_group" else val),
        ):
            _draw_panel(panel)
        assert doc.group == "player"

        # New Clip button adds a clip
        with patch(
            "scripts.ui.panels.animation_properties.widgets.button",
            side_effect=lambda lbl, **_kw: "New Clip" in lbl,
        ):
            _draw_panel(panel)
        assert len(doc.clips) == 2

        # Duplicate active clip
        with patch(
            "scripts.ui.panels.animation_properties.widgets.icon_button",
            side_effect=lambda _ic, id_suffix="", **_kw: id_suffix == "clip_dup",
        ):
            _draw_panel(panel)
        assert len(doc.clips) == 3

        # Trigger rename mode via edit icon button
        active_name = doc.active_clip_name
        assert active_name is not None
        with patch(
            "scripts.ui.panels.animation_properties.widgets.icon_button",
            side_effect=lambda _ic, id_suffix="", **_kw: id_suffix == "clip_ren",
        ):
            _draw_panel(panel)
        assert panel._rename.is_editing(active_name)

        # Render inline rename commit
        with (
            patch.object(panel._rename, "draw_input", return_value=True),
            patch.object(panel._rename, "resolve", return_value=(True, "renamed_clip")),
        ):
            _draw_panel(panel)
        assert "renamed_clip" in doc.clips

        # Delete clip opens confirm modal
        with patch(
            "scripts.ui.panels.animation_properties.widgets.icon_button",
            side_effect=lambda _ic, id_suffix="", **_kw: id_suffix == "clip_del",
        ):
            _draw_panel(panel)
        assert panel._confirm._pending is not None
        # Confirm delete callback executes DeleteClipCommand
        action = panel._confirm._pending.on_confirm
        assert action is not None
        action()
        assert "renamed_clip" not in doc.clips
    finally:
        imgui.destroy_context(ctx)


def test_clip_and_frame_property_editing(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    doc = _make_doc()
    proj.workspace.add(doc)
    hist = HistoryService(project=proj)
    assets = MagicMock()
    assets.try_get_asset.return_value = FakeTexture(width=64, height=32, source_rect=(4, 4, 16, 16))
    panel = AnimationProperties(
        proj,
        plyunit.EventBus(),
        metadata=MetadataService(project=proj),
        assets=assets,
        history=hist,
    )

    ctx = _new_ctx()
    try:
        clip = doc.active_clip
        assert clip is not None

        # Toggle loop, paused, default_source_rect, frame override duration, override source_rect
        with (
            patch(
                "scripts.ui.panels.animation_properties.imgui.checkbox",
                side_effect=lambda lbl, val: (
                    lbl in (
                        "Loop##clip_loop",
                        "Paused##clip_paused",
                        "Default Source Rect##clip_has_def_rect",
                        "Override duration##frame_ovr_dur",
                        "Override source_rect##frame_ovr_rect",
                    ),
                    not val,
                ),
            ),
            patch(
                "scripts.ui.panels.animation_properties.imgui.input_float",
                side_effect=[
                    (True, 0.0),    # speed clamped to 0.01
                    (True, 0.0),    # default_duration clamped to 0.001
                    (False, 0.1),   # frame duration
                ],
            ),
        ):
            _draw_panel(panel)

        assert clip.loop is False
        assert clip.paused is True
        assert clip.speed == 0.01
        assert clip.default_duration == 0.001
        assert clip.default_source_rect == (0, 0, 16, 16)
        assert clip.frames[0].duration is not None
        assert clip.frames[0].source_rect == (0, 0, 16, 16)

        # Default frame rect falls back to texture source_rect when clip has no default
        clip.default_source_rect = None
        assert panel._default_frame_rect(clip, clip.frames[0]) == (4, 4, 16, 16)

        # Missing texture falls back to (0, 0, 16, 16) and renders missing asset_id text
        assets.try_get_asset.return_value = None
        assert panel._default_frame_rect(clip, clip.frames[0]) == (0, 0, 16, 16)
        _draw_panel(panel)

        # Pick... button opens single-select AssetPickerModal
        with patch(
            "scripts.ui.panels.animation_properties.widgets.button",
            side_effect=lambda lbl, **_kw: lbl == "Pick...",
        ):
            _draw_panel(panel)
        assert panel._picker._on_confirm is not None
        cb = panel._picker._on_confirm
        assert cb is not None
        cb(["hero:jump_0"])
        assert clip.frames[0].asset_id == "hero:jump_0"

        # Gesture begin/end helpers
        panel._begin_gesture()
        assert hist.in_gesture
        panel._end_gesture()
        assert not hist.in_gesture
    finally:
        imgui.destroy_context(ctx)


def test_animation_properties_grid_button_single_mode(tmp_path: Path) -> None:
    proj_root = tmp_path / "proj"
    proj_root.mkdir()
    anim_path = proj_root / "data" / "animations" / "hand.json"
    anim_path.parent.mkdir(parents=True)
    anim_path.write_text("{}", encoding="utf-8")

    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    proj.open_project(proj_root)
    doc = _make_doc()
    doc.file_path = anim_path
    proj.workspace.add(doc)
    hist = HistoryService(project=proj)
    assets = MagicMock()
    assets.try_get_asset.return_value = FakeTexture(width=96, height=16)
    meta = MetadataService(project=proj)
    panel = AnimationProperties(
        proj, plyunit.EventBus(), metadata=meta, assets=assets, history=hist
    )

    ctx = _new_ctx()
    try:
        clip = doc.active_clip
        assert clip is not None
        with patch(
            "scripts.ui.panels.animation_properties.widgets.button",
            side_effect=lambda lbl, **_kw: "Grid..." in lbl,
        ):
            _draw_panel(panel)

        assert panel._grid_picker._on_confirm is not None
        cb = panel._grid_picker._on_confirm
        cb(
            "hero:idle_0",
            [(32, 0, 16, 16)],
            GridParams(cell_width=16, cell_height=16),
            None,
        )
        assert clip.frames[0].source_rect == (32, 0, 16, 16)
        assert (
            meta.get_animation_asset_grid(
                anim_path, "hero:idle_0", session_id=doc.session_id
            )
            is not None
        )
        hist.undo()
        assert clip.frames[0].source_rect is None
    finally:
        imgui.destroy_context(ctx)
