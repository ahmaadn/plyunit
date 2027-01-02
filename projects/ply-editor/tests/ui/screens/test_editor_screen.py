"""Flow-oriented unit tests for EditorScreen."""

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
from scripts.core.models.animation_document import (  # noqa: E402
    AnimationClipEntry,
    AnimationDocument,
    AnimationFrameEntry,
)
from scripts.core.models.document import DocumentKind  # noqa: E402
from scripts.core.models.asset_document import ImageDocument  # noqa: E402
from scripts.core.models.texture_params import TextureParams  # noqa: E402
from scripts.core.models.editor_state import EditorStateService  # noqa: E402
from scripts.core.models.map_document import MapDocument  # noqa: E402
from scripts.core.models.tab_actions import TabAction, TabActionKind  # noqa: E402
from scripts.services.history import HistoryService  # noqa: E402
from scripts.services.jobs import JobService  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402
from scripts.utils.file_tree import FileTree  # noqa: E402
from tests.conftest import make_editor_screen  # noqa: E402


def _new_ctx():
    ctx = imgui.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(1280.0, 720.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    io.fonts.add_font_default()
    return ctx


def _draw(screen) -> None:
    imgui.new_frame()
    screen.draw()
    imgui.render()


def test_editor_screen_empty_image_anim_and_map_modes(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    bus = plyunit.EventBus()
    jobs = JobService()
    assets = MagicMock()
    assets.try_get_asset.return_value = None
    assets.list_texture_ids.return_value = []
    assets.get_texture_sheet_id.return_value = None
    screen = make_editor_screen(proj, bus, assets=assets, jobs=jobs, file_tree=FileTree())
    screen.sync(FileTree())

    ctx = _new_ctx()
    try:
        try:
            # Empty workspace hint + loading/error states
            _draw(screen)
            proj.workspace.begin_scan()
            proj.workspace.load_scanned_files = 15
            _draw(screen)
            proj.workspace.begin_asset_load(20)
            proj.workspace.load_done = 8
            _draw(screen)
            proj.workspace.fail_load("Scan boom")
            _draw(screen)
            proj.workspace.finish_load()

            # ImageDocument mode
            img = tmp_path / "a.png"
            img.write_bytes(b"fake")
            img_doc = ImageDocument(
                kind=DocumentKind.IMAGE,
                asset_id="a",
                asset_name="A",
                asset_type="image",
                image_path=img,
                texture_property=TextureParams(),
            )
            proj.workspace.add(img_doc)
            _draw(screen)

            # AnimationDocument mode with toolbar toggles and status labels
            anim_doc = AnimationDocument(
                kind=DocumentKind.ANIMATION,
                clips={
                    "idle": AnimationClipEntry(
                        name="idle",
                        frames=[AnimationFrameEntry(asset_id="a")],
                    )
                },
                active_clip_name="idle",
                selected_frame_index=0,
            )
            proj.workspace.add(anim_doc)
            _draw(screen)
            anim_doc.is_playing = True
            _draw(screen)
            anim_doc.active_clip.paused = True  # type: ignore[union-attr]
            _draw(screen)

            # MapDocument mode + console open + Rescan overlay states
            map_doc = MapDocument.new_empty()
            proj.workspace.add(map_doc)
            screen.show_console = True
            map_doc.map_assets_visible = True
            _draw(screen)
            proj.workspace.begin_scan()
            _draw(screen)
            proj.workspace.begin_asset_load(10)
            proj.workspace.load_done = 5
            _draw(screen)
            proj.workspace.finish_load()
        finally:
            jobs.shutdown(wait=False)
    finally:
        imgui.destroy_context(ctx)


def test_editor_screen_modals_and_confirm_callbacks(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    bus = plyunit.EventBus()
    jobs = JobService()
    deleted_paths: list[Path] = []
    tab_actions: list[list[TabAction]] = []
    bus.subscribe(events.TAB_ACTION_REQUEST, lambda acts: tab_actions.append(acts))

    screen = make_editor_screen(
        proj,
        bus,
        jobs=jobs,
        on_delete_map_confirmed=lambda p: deleted_paths.append(p),
    )
    try:
        doc = MapDocument.new_empty()
        proj.workspace.add(doc)

        # Tab close confirm request (out of range ignored, valid opens modal)
        bus.publish(events.TAB_CLOSE_CONFIRM_REQUESTED, 99)
        assert screen._close_confirm._pending is None
        bus.publish(events.TAB_CLOSE_CONFIRM_REQUESTED, 0)
        assert screen._close_confirm._pending is not None
        cb = screen._close_confirm._pending.on_confirm
        assert cb is not None
        cb()
        assert tab_actions[-1] == [TabAction(TabActionKind.CLOSE, 0, force=True)]

        # Delete map confirm callback invokes handler
        target = tmp_path / "level.map.json"
        bus.publish(events.EXPLORER_DELETE_MAP_REQUESTED, target)
        assert screen._delete_map_confirm._pending is not None
        dcb = screen._delete_map_confirm._pending.on_confirm
        assert dcb is not None
        dcb()
        assert deleted_paths == [target]
    finally:
        jobs.shutdown(wait=False)


def test_editor_screen_shortcuts_map_history_and_animation(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    bus = plyunit.EventBus()
    hist = HistoryService(project=proj)
    estate = EditorStateService()
    jobs = JobService()
    emitted: list[tuple[str, object]] = []
    for ev in (
        events.APP_SAVE_AS,
        events.APP_NEW_MAP,
        events.EDIT_COPY,
        events.EDIT_CUT,
        events.EDIT_PASTE,
        events.EDIT_DUPLICATE,
        events.EDIT_DELETE,
        events.MAP_FIT_REQUESTED,
        events.MAP_ZOOM_ACTUAL_REQUESTED,
        events.MAP_TOOL_CHANGED,
        events.ANIMATION_PLAY_TOGGLE,
        events.ANIMATION_STEP_FRAME,
        events.ANIMATION_FIT_REQUESTED,
    ):
        bus.subscribe(ev, lambda *a, _ev=ev: emitted.append((_ev, a[0] if a else None)))

    screen = make_editor_screen(proj, bus, history=hist, editor_state=estate, jobs=jobs)
    ctx = _new_ctx()
    try:
        try:
            imgui.new_frame()
            io = imgui.get_io()
            io.key_ctrl = True

            # History shortcuts
            with (
                patch.object(screen, "_shortcuts_blocked", return_value=False),
                patch.object(hist, "undo") as m_undo,
                patch.object(hist, "redo") as m_redo,
            ):
                with patch(
                    "scripts.ui.screens.editor_screen.imgui.is_key_pressed",
                    side_effect=lambda k, repeat=False: k == imgui.Key.z,
                ):
                    screen._handle_history_shortcuts(None)
                m_undo.assert_called_once()

                io.key_shift = True
                with patch(
                    "scripts.ui.screens.editor_screen.imgui.is_key_pressed",
                    side_effect=lambda k, repeat=False: k == imgui.Key.z,
                ):
                    screen._handle_history_shortcuts(None)
                m_redo.assert_called_once()

                with patch(
                    "scripts.ui.screens.editor_screen.imgui.is_key_pressed",
                    side_effect=lambda k, repeat=False: k == imgui.Key.s,
                ):
                    screen._handle_history_shortcuts(None)
                assert (events.APP_SAVE_AS, None) in emitted

                io.key_shift = False
                with patch(
                    "scripts.ui.screens.editor_screen.imgui.is_key_pressed",
                    side_effect=lambda k, repeat=False: k == imgui.Key.n,
                ):
                    screen._handle_history_shortcuts(None)
                assert (events.APP_NEW_MAP, None) in emitted

            # Map shortcuts (Ctrl+C, Delete, F, B tool)
            map_doc = MapDocument.new_empty()
            with patch.object(screen, "_shortcuts_blocked", return_value=False):
                io.key_ctrl = True
                with patch(
                    "scripts.ui.screens.editor_screen.imgui.is_key_pressed",
                    side_effect=lambda k, repeat=False: k == imgui.Key.c,
                ):
                    screen._handle_map_shortcuts(map_doc)
                assert (events.EDIT_COPY, None) in emitted

                io.key_ctrl = False
                with patch(
                    "scripts.ui.screens.editor_screen.imgui.is_key_pressed",
                    side_effect=lambda k, repeat=False: k == imgui.Key.e,
                ):
                    screen._handle_map_shortcuts(map_doc)
                assert estate.active_tool == "erase"
                assert (events.MAP_TOOL_CHANGED, "erase") in emitted

                with patch(
                    "scripts.ui.screens.editor_screen.imgui.is_key_pressed",
                    side_effect=lambda k, repeat=False: k == imgui.Key.f,
                ):
                    screen._handle_map_shortcuts(map_doc)
                assert (events.MAP_FIT_REQUESTED, None) in emitted

            # Animation shortcuts (Space, Left, Delete)
            anim_doc = AnimationDocument(
                kind=DocumentKind.ANIMATION,
                clips={
                    "idle": AnimationClipEntry(
                        name="idle",
                        frames=[AnimationFrameEntry(asset_id="a")],
                    )
                },
                active_clip_name="idle",
                selected_frame_index=0,
            )
            with patch.object(screen, "_shortcuts_blocked", return_value=False):
                with patch(
                    "scripts.ui.screens.editor_screen.imgui.is_key_pressed",
                    side_effect=lambda k, repeat=False: k == imgui.Key.space,
                ):
                    screen._handle_animation_shortcuts(anim_doc)
                assert (events.ANIMATION_PLAY_TOGGLE, None) in emitted

                with patch(
                    "scripts.ui.screens.editor_screen.imgui.is_key_pressed",
                    side_effect=lambda k, repeat=False: k == imgui.Key.left_arrow,
                ):
                    screen._handle_animation_shortcuts(anim_doc)
                assert (events.ANIMATION_STEP_FRAME, -1) in emitted

                with patch(
                    "scripts.ui.screens.editor_screen.imgui.is_key_pressed",
                    side_effect=lambda k, repeat=False: k == imgui.Key.delete,
                ):
                    screen._handle_animation_shortcuts(anim_doc)
                assert anim_doc.active_clip is not None
                assert len(anim_doc.active_clip.frames) == 0

            imgui.render()
        finally:
            jobs.shutdown(wait=False)
    finally:
        imgui.destroy_context(ctx)
