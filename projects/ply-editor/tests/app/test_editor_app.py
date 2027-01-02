"""Flow-oriented unit tests for EditorApp lifecycle, actions, and editing flows."""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import plyunit
from scripts.app import editor_app as editor_app_mod
from scripts.app.editor_app import EditorApp, _reveal_in_file_explorer, main
from scripts.core import events, limits
from scripts.core.errors import ProjectError
from scripts.core.models.map_document import MapDocument, MapObjectModel
from scripts.core.models.ui import StatusType
from scripts.core.models.workspace import ProjectLoadPhase, WorkspaceState


def _make_wired_app(tmp_path: Path) -> EditorApp:
    """Create an ``EditorApp`` with MagicMock collaborators and real EventBus."""
    app = EditorApp.__new__(EditorApp)
    app.bus = plyunit.EventBus()
    app._ui = MagicMock()
    app._sync_project = False
    app._assets_root_modal = MagicMock()
    app.project_service = MagicMock()
    app.project_service.project_active = True
    app.project_service.project_root = tmp_path
    app.metadata = MagicMock()
    app.project_service.project = SimpleNamespace(name="demo")
    app.project_service.project_created_at = None
    app.project_service.excludes = MagicMock()
    app.project_service.workspace = MagicMock()
    app.project_service.workspace.active = None
    app.project_service.workspace.scanning = False
    app.project_service.workspace.is_loading = False
    app.project_service.workspace.load_phase = ProjectLoadPhase.IDLE
    app.project_service.ui = MagicMock()
    app.project_service.global_ = MagicMock()
    app.project_service.global_.is_dark_theme = True
    app.project_service.global_.theme = "dark"
    app.project_service.global_.last_project = None
    app.project_service.global_.ui = MagicMock()
    app.project_service.global_.ui.color_u8.return_value = (20, 20, 24, 255)

    app.start_screen = MagicMock()
    app.editor_screen = MagicMock()
    app.editor_screen.layout.viewport.contains.return_value = True
    app.editor_screen.show_console = False

    app.assets = MagicMock()
    app.assets.has_staged_load = False
    app.assets.start_staged_load.return_value = 0
    app.history = MagicMock()
    app.clipboard = MagicMock()
    app.clipboard.has_content = False
    app.clipboard.has_tiles = False
    app.clipboard.has_objects = False
    app.clipboard.last_kind = "tiles"

    app.play_service = MagicMock()
    app.play_service.is_running = False
    app.play_service.poll_status.return_value = None
    app.play_service.start.return_value = True

    app.log_service = MagicMock()
    app.jobs = MagicMock()
    app.jobs.pending_count = 0
    app.file_tree = MagicMock()
    app.file_tree.root_path = None
    app.scanner = MagicMock()
    app.scanner.poll.return_value = None
    app.scanner.progress.return_value = None
    app.scanner.last_reason = "open"

    app.camera = MagicMock()
    app.window = MagicMock()
    app.window.unscaled_dt = 0.016
    app.renderer = MagicMock()
    app.input = MagicMock()
    app.input.is_down.return_value = False
    app.input.is_pressed.return_value = False
    app.mouse = MagicMock()

    app.image_canvas = MagicMock()
    app.animation_canvas = MagicMock()
    app.map_canvas = MagicMock()
    app.map_canvas.hovered_cell = None
    app.documents = MagicMock()
    app.documents.save_active.return_value = True
    return app


def test_reveal_in_file_explorer_platforms(tmp_path: Path) -> None:
    target_file = tmp_path / "map.json"
    target_file.write_text("{}", encoding="utf-8")

    with (
        patch.object(sys, "platform", "win32"),
        patch("scripts.app.editor_app.subprocess.Popen") as popen,
        patch("scripts.app.editor_app.os.startfile", create=True) as startfile,
    ):
        _reveal_in_file_explorer(target_file)
        popen.assert_called_once_with(["explorer", "/select,", str(target_file.resolve())])
        _reveal_in_file_explorer(tmp_path)
        startfile.assert_called_once_with(str(tmp_path.resolve()))

    with (
        patch.object(sys, "platform", "darwin"),
        patch("scripts.app.editor_app.subprocess.Popen") as popen,
    ):
        _reveal_in_file_explorer(target_file)
        popen.assert_called_with(["open", "-R", str(target_file.resolve())])
        _reveal_in_file_explorer(tmp_path)
        popen.assert_called_with(["open", str(tmp_path.resolve())])

    with (
        patch.object(sys, "platform", "linux"),
        patch("scripts.app.editor_app.subprocess.Popen") as popen,
    ):
        _reveal_in_file_explorer(target_file)
        popen.assert_called_once_with(["xdg-open", str(tmp_path.resolve())])


def test_open_last_project_and_request_open_flows(tmp_path: Path) -> None:
    app = _make_wired_app(tmp_path)

    # No last project -> noop
    app.open_last_project()
    app.scanner.start.assert_not_called()

    # Missing last project -> clears last_project and prunes
    missing = tmp_path / "missing_proj"
    app.project_service.global_.last_project = str(missing)
    app.open_last_project()
    assert app.project_service.global_.last_project is None
    app.project_service.global_.prune_missing.assert_called_once()
    assert app.project_service.workspace.scanning is False

    # New project without .ply-editor opens assets_root_modal
    new_proj = tmp_path / "new_proj"
    new_proj.mkdir()
    with patch("scripts.app.editor_app.ask_project_folder", return_value=str(new_proj)):
        app.on_open_project_folder()
    app._assets_root_modal.open.assert_called_once()
    # Invoke modal callback to finish opening
    callback = app._assets_root_modal.open.call_args.args[1]
    app.project_service.project_created_at = "now"
    callback(new_proj, "assets")
    app.project_service.open_project.assert_called_once_with(
        new_proj, initial_assets_root="assets"
    )
    assert "scaffold created" in app.project_service.ui.set_status.call_args.args[0]

    # Cancelled folder dialog -> noop
    app.project_service.open_project.reset_mock()
    with patch("scripts.app.editor_app.ask_project_folder", return_value=None):
        app.on_open_project_folder()
    app.project_service.open_project.assert_not_called()

    # Existing project with .ply-editor opens directly
    existing = tmp_path / "existing_proj"
    (existing / limits.PROJECT_DIR_NAME).mkdir(parents=True)
    app.project_service.global_.last_project = str(existing)
    app.open_last_project()
    app.project_service.open_project.assert_called_once_with(
        existing, initial_assets_root=None
    )


def test_save_map_delete_reveal_theme_refresh_close_unload(tmp_path: Path) -> None:
    app = _make_wired_app(tmp_path)

    # Inactive project guards
    app.project_service.project_active = False
    app.on_save()
    app.on_save_as()
    app.on_new_map()
    app.on_open_map()
    app.on_refresh_assets()
    app.documents.save_active.assert_not_called()
    app.scanner.start.assert_not_called()

    # Active project save flows
    app.project_service.project_active = True
    app.project_service.workspace.active = None
    app.on_save()
    app.project_service.save.assert_called_once()
    app.project_service.ui.set_status.assert_called_with("Saved")

    app.project_service.workspace.active = object()
    app.documents.save_active.return_value = False
    app.on_save()
    app.project_service.mark_dirty.assert_called_once()

    app.on_save_as()
    app.documents.save_active_as.assert_called_once()
    app.on_new_map(tmp_path)
    app.documents.on_new_map.assert_called_once_with(tmp_path)
    app.on_open_map(tmp_path / "m.json")
    app.documents.on_open_map.assert_called_once_with(tmp_path / "m.json")

    # Explorer reveal success & error
    with patch("scripts.app.editor_app._reveal_in_file_explorer") as reveal:
        app.on_explorer_reveal(tmp_path)
        reveal.assert_called_once_with(tmp_path)
    with patch(
        "scripts.app.editor_app._reveal_in_file_explorer",
        side_effect=OSError("boom"),
    ):
        app.on_explorer_reveal(tmp_path)
        assert app.project_service.ui.set_status.call_args.args[1] == StatusType.ERROR

    # Delete map confirmed (success & OSError)
    map_file = tmp_path / "level.json"
    map_file.write_text("{}", encoding="utf-8")
    app.on_delete_map_confirmed(map_file)
    assert not map_file.exists()
    app.documents.close_tabs_for_path.assert_called_once_with(map_file.resolve())
    app.scanner.start.assert_called()

    with patch.object(Path, "exists", return_value=True), patch.object(
        Path, "unlink", side_effect=OSError("locked")
    ):
        app.on_delete_map_confirmed(map_file)
        assert app.project_service.ui.set_status.call_args.args[1] == StatusType.ERROR

    # Add tiles, toggle theme, close project, unload
    app.on_add_tiles_requested(["t1", "t2"])
    app.editor_screen.tileset_palette_panel.add_asset_ids.assert_called_once_with(
        ["t1", "t2"]
    )
    with patch("scripts.app.editor_app.apply_theme") as apply_theme_mock:
        app.on_toggle_theme()
        assert app.project_service.global_.theme == "light"
        apply_theme_mock.assert_called_once()
        app.project_service.save_global_config.assert_called()

    app.on_close_project()
    app.project_service.close_project.assert_called_once()
    app.map_canvas.chunk_cache.dispose.assert_called_once()
    app.assets.clear_all.assert_called()

    app.on_unload()
    app.scanner.cancel.assert_called_with(wait=True)
    app.assets.cancel_staged_load.assert_called_with(wait=True)
    app.jobs.shutdown.assert_called_once()
    app.log_service.detach_logger.assert_called_once()


def test_three_stage_loading_refresh_and_open_failure(tmp_path: Path) -> None:
    app = _make_wired_app(tmp_path)
    app.project_service.workspace = WorkspaceState()
    app._ui.want_capture_mouse.return_value = False
    app._ui.want_capture_keyboard.return_value = False

    # Open failure falls back to StartScreen with error
    app.project_service.open_project.side_effect = ProjectError("corrupt config")
    app._finish_open_project(tmp_path / "bad_proj")
    assert app.project_service.project_active is False
    assert app._sync_project is False
    assert "bad_proj" in app.start_screen.error
    app.project_service.open_project.side_effect = None

    # Stage 1 -> Stage 2 (real tree built disabled immediately) -> Stage 3 (IDLE)
    app.project_service.project_active = True
    app.project_service.workspace.begin_scan()
    app.scanner.progress.return_value = SimpleNamespace(files=12)
    fake_scan = SimpleNamespace(cancelled=False)
    app.scanner.poll.return_value = fake_scan
    app.scanner.last_reason = "open"
    app.assets.start_staged_load.return_value = 4

    with (
        patch.object(editor_app_mod.pr, "get_mouse_x", return_value=10, create=True),
        patch.object(editor_app_mod.pr, "get_mouse_y", return_value=10, create=True),
    ):
        app.update(0.016)
        assert app.project_service.workspace.load_phase is ProjectLoadPhase.LOADING_ASSETS
        assert app.project_service.workspace.load_total == 4
        assert app.file_tree.build.call_args.kwargs["resolve_asset_id"] is None

        # Multi-frame staged pump (not finished yet)
        app.scanner.poll.return_value = None
        app.scanner.progress.return_value = None
        app.assets.has_staged_load = True
        app.assets.pump_staged_load.return_value = SimpleNamespace(
            done=2,
            total=4,
            finished=False,
            scan=fake_scan,
            reason="open",
            failed_configs_changed=False,
        )
        app.update(0.016)
        assert app.project_service.workspace.load_done == 2
        assert app.project_service.workspace.load_phase is ProjectLoadPhase.LOADING_ASSETS
        app.documents.update.assert_not_called()

        # Final frame with failed_configs_changed=True rebuilds tree preserving open dirs
        app.file_tree.open_dir_paths.return_value = {"assets"}
        app.assets.pump_staged_load.return_value = SimpleNamespace(
            done=4,
            total=4,
            finished=True,
            scan=fake_scan,
            reason="refresh",
            failed_configs_changed=True,
        )
        app.assets.has_staged_load = True
        app.update(0.016)
        assert app.project_service.workspace.load_phase is ProjectLoadPhase.IDLE
        app.file_tree.restore_open_dirs.assert_called_once_with({"assets"})
        app.assets.has_staged_load = False

    # Refresh keeps open tabs intact and ignores re-entry while already loading
    map_doc = MapDocument.new_empty(path=tmp_path / "m.json")
    app.project_service.workspace.add(map_doc)
    app.scanner.start.reset_mock()
    app.file_tree.reset.reset_mock()
    app.on_refresh_assets()
    app.file_tree.reset.assert_called_once()
    assert len(app.project_service.workspace.tabs) == 1
    app.scanner.start.assert_called_once()

    app.project_service.workspace.begin_scan()
    app.scanner.start.reset_mock()
    app.on_refresh_assets()
    app.scanner.start.assert_not_called()


def test_play_toggle_flows(tmp_path: Path) -> None:
    app = _make_wired_app(tmp_path)

    app.project_service.project_active = False
    app.on_play_toggle()
    assert app.project_service.ui.set_status.call_args.args[1] == StatusType.WARNING

    app.project_service.project_active = True
    app.play_service.is_running = True
    app.on_play_toggle()
    app.play_service.stop.assert_called_once()

    app.play_service.is_running = False
    app.on_play_toggle()  # missing main.py
    assert app.editor_screen.show_console is True
    app.log_service.append.assert_called_once()

    entry = tmp_path / "main.py"
    entry.write_text("print('hi')", encoding="utf-8")
    app.editor_screen.show_console = False
    app.play_service.start.return_value = True
    app.on_play_toggle()
    assert "Playing" in app.project_service.ui.set_status.call_args.args[0]

    app.play_service.start.return_value = False
    app.on_play_toggle()
    assert app.editor_screen.show_console is True
    assert app.project_service.ui.set_status.call_args.args[1] == StatusType.ERROR


def test_edit_copy_cut_paste_duplicate_delete_flows(tmp_path: Path) -> None:
    app = _make_wired_app(tmp_path)

    # Non-map active document -> all no-ops
    app.on_edit_copy()
    app.on_edit_cut()
    app.on_edit_paste()
    app.on_edit_duplicate()
    app.on_edit_delete()
    app.history.execute.assert_not_called()

    doc = MapDocument.new_empty(path=tmp_path / "m.json")
    layer_id = doc.ensure_active_layer()
    doc.set_tile(layer_id, 0, 0, 5)
    app.project_service.workspace.active = doc

    # Tile selection: copy, duplicate, paste, delete
    doc.selected_tiles_rect = (0, 0, 1, 1)
    app.clipboard.copy_tiles.return_value = True
    app.on_edit_copy()
    app.clipboard.copy_tiles.assert_called_once_with(doc, layer_id, (0, 0, 1, 1))

    app.on_edit_duplicate()
    app.history.execute.assert_called_once()
    assert doc.selected_tiles_rect == (1, 0, 1, 1)

    # Paste tiles fallback to hovered_cell, then selected_tiles_rect, then (0, 0)
    app.clipboard.has_content = True
    app.clipboard.has_tiles = True
    app.clipboard.last_kind = "tiles"
    app.clipboard.paste_tiles_at.return_value = MagicMock()
    app.on_edit_paste()
    app.clipboard.paste_tiles_at.assert_called_with(doc, 1, 0)

    doc.selected_tiles_rect = None
    app.on_edit_paste()
    app.clipboard.paste_tiles_at.assert_called_with(doc, 0, 0)

    doc.selected_tiles_rect = (0, 0, 1, 1)
    app.on_edit_cut()
    assert app.history.execute.call_count >= 3

    # Object selection: copy, duplicate, paste, delete
    doc.selected_tiles_rect = None
    obj = MapObjectModel(type="hero", world_x=10.0, world_y=20.0)
    doc.objects.append(obj)
    doc.selected_object_indices = [0]
    app.clipboard.copy_objects.return_value = True
    app.on_edit_copy()
    app.clipboard.copy_objects.assert_called_once_with(doc, [0])

    app.on_edit_duplicate()
    app.clipboard.last_kind = "objects"
    app.clipboard.has_objects = True
    app.clipboard.paste_objects.return_value = SimpleNamespace(objects=[obj])
    app.on_edit_paste()
    app.on_edit_delete()


def test_update_draw_ui_and_main(tmp_path: Path) -> None:
    app = _make_wired_app(tmp_path)
    app.play_service.poll_status.return_value = 0
    app.project_service.workspace.active = MapDocument.new_empty(
        path=tmp_path / "m.json"
    )
    app.scanner.poll.return_value = SimpleNamespace(cancelled=True)
    app.scanner.last_reason = "refresh"
    app.input.is_down.side_effect = lambda key: key == "ctrl"
    app.input.is_pressed.side_effect = lambda key: key == events.APP_SAVE
    app._ui.want_capture_mouse.return_value = False
    app._ui.want_capture_keyboard.return_value = False

    save_calls: list[str] = []
    app.bus.subscribe(events.APP_SAVE, lambda: save_calls.append("saved"))

    with (
        patch.object(editor_app_mod.pr, "get_mouse_x", return_value=10, create=True),
        patch.object(editor_app_mod.pr, "get_mouse_y", return_value=10, create=True),
    ):
        app.update(0.016)

    assert save_calls == ["saved"]
    app.map_canvas.prepare_cache.assert_called_once()
    app.assets.start_staged_load.assert_called_once()
    app.file_tree.build.assert_called_once()
    app.file_tree.bind_asset_ids.assert_called_once()
    assert app.editor_screen.sync.call_count == 2
    assert "cancelled" in app.project_service.ui.set_status.call_args.args[0]

    # _draw_ui renders editor_screen immediately even while _sync_project is False
    app.project_service.project_active = False
    app._draw_ui()
    app.start_screen.draw.assert_called_once()
    assert app._sync_project is False

    app.project_service.project_active = True
    app._sync_project = False
    app._draw_ui()
    app.editor_screen.draw.assert_called_once()
    assert app.ui is app._ui

    # main() wires AppConfig and calls app.run()
    fake_cfg = MagicMock()
    fake_cfg.window_width = 1280
    fake_cfg.window_height = 800
    fake_cfg.theme = "dark"
    fake_cfg.ui.color_u8.return_value = (10, 10, 10, 255)
    fake_cfg.ui.font = MagicMock()
    fake_app = MagicMock()
    with (
        patch("scripts.app.editor_app.ProjectService") as proj_cls,
        patch("scripts.app.editor_app.plyunit.init", return_value=fake_app) as init_fn,
        patch("scripts.app.editor_app.load_font") as load_font_mock,
    ):
        proj_cls.return_value.load_global_config.return_value = fake_cfg
        main()
        init_fn.assert_called_once()
        load_font_mock.assert_called_once()
        fake_app.run.assert_called_once()


def test_on_load_wires_services_hotkeys_and_subscriptions() -> None:
    app = EditorApp.__new__(EditorApp)
    app.assets = MagicMock()
    app.renderer = MagicMock()
    app.config = SimpleNamespace(window_width=1280, window_height=800)
    fake_ui = MagicMock()
    app.one = MagicMock(return_value=fake_ui)  # type: ignore[method-assign]

    with contextlib.ExitStack() as stack:
        proj_cls = stack.enter_context(patch("scripts.app.editor_app.ProjectService"))
        stack.enter_context(patch("scripts.app.editor_app.MetadataService"))
        stack.enter_context(
            patch(
                "scripts.app.editor_app.plyunit.EventBus",
                return_value=plyunit.EventBus(),
            )
        )
        stack.enter_context(patch("scripts.app.editor_app.plyunit.Mouse"))
        input_cls = stack.enter_context(patch("scripts.app.editor_app.plyunit.Input"))
        stack.enter_context(patch("scripts.app.editor_app.CameraCanvas2D"))
        apply_theme_mock = stack.enter_context(
            patch("scripts.app.editor_app.apply_theme")
        )
        for target in (
            "scripts.app.editor_app.LogService",
            "scripts.app.editor_app.HistoryService",
            "scripts.app.editor_app.ClipboardService",
            "scripts.app.editor_app.PlayService",
            "scripts.app.editor_app.JobService",
            "scripts.app.editor_app.FileTree",
            "scripts.app.editor_app.ScanWorker",
            "scripts.app.editor_app.StartScreen",
            "scripts.app.editor_app.AssetsRootModal",
            "scripts.app.editor_app.EditorScreen",
            "scripts.app.editor_app.RegionOverlay",
            "scripts.app.editor_app.ImageCanvas",
            "scripts.app.editor_app.AnimationCanvas",
            "scripts.app.editor_app.MapCanvas",
            "scripts.app.editor_app.DocumentService",
        ):
            stack.enter_context(patch(target))
        proj_cls.return_value.global_.last_project = None
        proj_cls.return_value.global_.is_dark_theme = True
        app.on_load()

    assert app.renderer.create_pass.call_count == 2
    apply_theme_mock.assert_called_once()
    fake_ui.add_draw.assert_called_once_with(app._draw_ui)
    assert input_cls.return_value.bind.call_count == 6
    assert app._sync_project is False
