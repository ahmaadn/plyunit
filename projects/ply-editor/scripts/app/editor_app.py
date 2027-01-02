"""Composition root and bootstrap entry point for ply-editor."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

import pyray as pr

import plyunit
from scripts.app import paths
from scripts.canvases.animation_canvas import AnimationCanvas
from scripts.canvases.image_canvas import ImageCanvas
from scripts.canvases.map_canvas import MapCanvas
from scripts.canvases.map_canvas._grid import EditorGrid
from scripts.core import events, limits
from scripts.core.commands.map_commands import (
    DeleteObjectsCommand,
    PaintTilesCommand,
    PasteObjectsCommand,
)
from scripts.core.errors import ProjectError
from scripts.core.models.asset_document import ImageDocument
from scripts.core.models.editor_state import EditorStateService
from scripts.core.models.map_document import MapDocument
from scripts.core.models.ui import StatusType
from scripts.core.models.workspace import WorkspaceState
from scripts.services.assets import AssetService
from scripts.services.documents import DocumentService
from scripts.services.editor_camera import CameraCanvas2D
from scripts.services.history import HistoryService
from scripts.services.jobs import JobService
from scripts.services.logs import LogService
from scripts.services.metadata import MetadataService
from scripts.services.play import PlayService
from scripts.services.project import ProjectService
from scripts.services.region_overlay import RegionOverlay
from scripts.services.scan import ScanWorker
from scripts.ui.framework.theme import apply_theme, load_font
from scripts.ui.modals.assets_root import AssetsRootModal
from scripts.ui.screens.editor_screen import EditorScreen
from scripts.ui.screens.start_screen import StartScreen
from scripts.utils.clipboard import ClipboardService
from scripts.utils.dialog import ask_project_folder
from scripts.utils.file_tree import FileTree

__all__ = ("EditorApp", "main")

logger = logging.getLogger(__name__)


def _reveal_in_file_explorer(path: Path) -> None:
    target = path.resolve()
    folder = target if target.is_dir() else target.parent
    if sys.platform == "win32":
        if target.is_file():
            subprocess.Popen(["explorer", "/select,", str(target)])
        else:
            os.startfile(str(folder))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        if target.is_file():
            subprocess.Popen(["open", "-R", str(target)])
        else:
            subprocess.Popen(["open", str(folder)])
    else:
        subprocess.Popen(["xdg-open", str(folder)])


class EditorApp(plyunit.App):
    """Root application unit owning editor services, canvases, and wiring."""

    # pyrefly: ignore [bad-override-mutable-attribute]
    assets: AssetService

    def on_load(self) -> None:
        self.workspace = WorkspaceState()
        self.editor_state = EditorStateService()
        self.project_service = ProjectService(
            global_config_path=paths.GLOBAL_CONFIG_PATH,
            workspace=self.workspace,
            ui=self.editor_state.ui,
        )
        self.project_service.load_global_config()
        self.project_service.global_.prune_missing()
        self.project_service.save_global_config()
        self.metadata = MetadataService(project=self.project_service)

        self.bus = plyunit.EventBus()
        self.mouse = plyunit.Mouse()
        self.input = plyunit.Input()
        # pyrefly: ignore [bad-override-mutable-attribute]
        self.camera: CameraCanvas2D = CameraCanvas2D(
            (limits.CAMERA_VIRTUAL_WIDTH, limits.CAMERA_VIRTUAL_HEIGHT),
            position=(0.0, 0.0),
            zoom=2.0,
        )
        assert self.config is not None

        self.renderer.create_pass(
            "world", order=0, min_layer=0, max_layer=799, screen_space=False
        )
        self.renderer.create_pass(
            "ui", order=10, min_layer=800, max_layer=999, screen_space=True
        )
        ui: plyunit.ImGui = self.one("@ImGui", scope="global")  # type: ignore[assignment]
        self._ui = ui
        apply_theme(
            dark=self.project_service.global_.is_dark_theme,
            ui_config=self.project_service.global_.ui,
        )

        # Core services
        self.log_service = LogService()
        self.log_service.attach_root_logger()
        self.history = HistoryService(project=self.project_service)
        self.clipboard = ClipboardService()
        self.play_service = PlayService(log_service=self.log_service)
        self.jobs = JobService()
        self.file_tree = FileTree()
        self.scanner = ScanWorker(self.project_service)

        # Single owner of APP_SAVE lives here in EditorApp.
        self.bus.subscribe(events.APP_OPEN_FOLDER_PROJECT, self.on_open_project_folder)
        self.bus.subscribe(
            events.APP_OPEN_PROJECT_BY_PATH, self.on_open_project_by_path
        )
        self.bus.subscribe(events.APP_NEW_MAP, self.on_new_map)
        self.bus.subscribe(events.APP_OPEN_MAP, self.on_open_map)
        self.bus.subscribe(events.APP_SAVE, self.on_save)
        self.bus.subscribe(events.APP_SAVE_AS, self.on_save_as)
        self.bus.subscribe(events.APP_REFRESH_ASSETS, self.on_refresh_assets)
        self.bus.subscribe(events.APP_CLOSE_PROJECT, self.on_close_project)
        self.bus.subscribe(events.APP_TOGGLE_THEME, self.on_toggle_theme)
        self.bus.subscribe(events.APP_PLAY_TOGGLE, self.on_play_toggle)
        self.bus.subscribe(events.EDIT_COPY, self.on_edit_copy)
        self.bus.subscribe(events.EDIT_CUT, self.on_edit_cut)
        self.bus.subscribe(events.EDIT_PASTE, self.on_edit_paste)
        self.bus.subscribe(events.EDIT_DUPLICATE, self.on_edit_duplicate)
        self.bus.subscribe(events.EDIT_DELETE, self.on_edit_delete)
        self.bus.subscribe(events.MAP_ADD_TILES_REQUESTED, self.on_add_tiles_requested)
        self.bus.subscribe(events.EXPLORER_REVEAL_REQUESTED, self.on_explorer_reveal)

        # UI screens
        self.start_screen = StartScreen(self.project_service, self.bus)
        self._assets_root_modal = AssetsRootModal()
        self.editor_screen = EditorScreen(
            self.project_service,
            self.bus,
            metadata=self.metadata,
            assets=self.assets,
            history=self.history,
            clipboard=self.clipboard,
            play_service=self.play_service,
            log_service=self.log_service,
            editor_state=self.editor_state,
            jobs=self.jobs,
            camera=self.camera,
            file_tree=self.file_tree,
            on_delete_map_confirmed=self.on_delete_map_confirmed,
        )
        self.editor_screen.layout.apply_spacing(self.project_service.global_.ui.spacing)
        self._sync_project = False
        self._ui.add_draw(self._draw_ui)

        # Editor viewport nodes & document coordinator (explicit wiring)
        self.region_overlay = RegionOverlay(
            project=self.project_service,
            history=self.history,
            camera=self.camera,
            mouse=self.mouse,
        )
        self.image_canvas = ImageCanvas(
            self.region_overlay,
            project=self.project_service,
            metadata=self.metadata,
            history=self.history,
            camera=self.camera,
            bus=self.bus,
            assets=self.assets,
            input_svc=self.input,
            mouse=self.mouse,
            viewport=self.editor_screen.layout,  # type: ignore[arg-type]
        )
        self.animation_canvas = AnimationCanvas(
            project=self.project_service,
            camera=self.camera,
            bus=self.bus,
            assets=self.assets,
            input_svc=self.input,
            mouse=self.mouse,
            viewport=self.editor_screen.layout,  # type: ignore[arg-type]
        )
        self.map_canvas = MapCanvas(
            grid=EditorGrid(),
            project=self.project_service,
            metadata=self.metadata,
            history=self.history,
            camera=self.camera,
            bus=self.bus,
            assets=self.assets,
            input_svc=self.input,
            mouse=self.mouse,
            viewport=self.editor_screen.layout,  # type: ignore[arg-type]
            editor_state=self.editor_state,
        )
        self.documents = DocumentService(
            project=self.project_service,
            metadata=self.metadata,
            assets=self.assets,
            bus=self.bus,
            camera=self.camera,
            image_canvas=self.image_canvas,
            animation_canvas=self.animation_canvas,
            map_canvas=self.map_canvas,
            jobs=self.jobs,
        )

        # Hotkeys
        self.mouse.emit_to_bus = False
        self.input.emit_to_bus = False
        self.input.bind(
            "ctrl",
            plyunit.KeyBinding.KEY_LEFT_CONTROL,
            plyunit.KeyBinding.KEY_RIGHT_CONTROL,
        )
        self.input.bind(
            "shift",
            plyunit.KeyBinding.KEY_LEFT_SHIFT,
            plyunit.KeyBinding.KEY_RIGHT_SHIFT,
        )
        self.input.bind("left_shift", plyunit.KeyBinding.KEY_LEFT_SHIFT)
        self.input.bind("right_shift", plyunit.KeyBinding.KEY_RIGHT_SHIFT)
        self.input.bind("space", plyunit.KeyBinding.KEY_SPACE)
        self.input.bind(events.APP_SAVE, plyunit.KeyBinding.KEY_S.with_mods(ctrl=True))

        self.open_last_project()

    def update(self, dt: float) -> None:
        self.camera.update(self.window.unscaled_dt)
        self.jobs.pump()
        exit_code = self.play_service.poll_status()
        if exit_code is not None:
            status = StatusType.INFO if exit_code == 0 else StatusType.WARNING
            self.project_service.ui.set_status(
                f"Game exited (code {exit_code})", status=status
            )

        if self.project_service.project_active and isinstance(
            self.project_service.workspace.active, MapDocument
        ):
            # Bake chunk RTs strictly before BeginDrawing / camera mode.
            self.map_canvas.prepare_cache()

        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background(
            self.project_service.global_.ui.color_u8(
                self.project_service.global_.theme, "bg"
            )
        )

        scan_progress = self.scanner.progress()
        if scan_progress is not None:
            self.project_service.workspace.load_scanned_files = scan_progress.files

        scan_result = self.scanner.poll()
        if scan_result is not None:
            reason = self.scanner.last_reason or "open"
            self.file_tree.build(
                self.project_service.project_root,
                scan_result,
                resolve_asset_id=None,
            )
            self.editor_screen.sync(self.file_tree)
            total = self.assets.start_staged_load(scan_result, reason=reason)
            if total > 0:
                self.project_service.workspace.begin_asset_load(total)
                self.project_service.ui.set_status(
                    f"Loading assets (0/{total})...", status=StatusType.INFO
                )
            else:
                self._finalize_project_load(
                    scan_result,
                    reason=reason,
                    failed_configs_changed=False,
                )

        if self.assets.has_staged_load:
            progress = self.assets.pump_staged_load(
                budget_ms=limits.ASSET_UPLOAD_BUDGET_MS
            )
            self.project_service.workspace.load_done = progress.done
            self.project_service.workspace.load_total = progress.total
            if progress.finished:
                self._finalize_project_load(
                    progress.scan,
                    reason=progress.reason,
                    failed_configs_changed=progress.failed_configs_changed,
                )

        if self.project_service.project_active:
            is_loading = (
                self.project_service.workspace.is_loading
                or self.project_service.workspace.scanning
            )
            if not is_loading and not self._sync_project:
                self.editor_screen.sync(self.file_tree)
                self._sync_project = True

            outside_viewport = not self.editor_screen.layout.viewport.contains(
                float(pr.get_mouse_x()), float(pr.get_mouse_y())
            )
            wants_mouse = self.ui.want_capture_mouse() or outside_viewport
            wants_keyboard = self.ui.want_capture_keyboard()

            if not is_loading:
                if (
                    not wants_keyboard
                    and self.input.is_down("ctrl")
                    and not self.input.is_down("shift")
                    and self.input.is_pressed(events.APP_SAVE)
                ):
                    self.bus.publish(events.APP_SAVE)
                self.documents.update(
                    dt,
                    imgui_wants_mouse=wants_mouse,
                    imgui_wants_keyboard=wants_keyboard,
                )
            self.metadata.flush_due()

        self.documents.render_submit(self.renderer)
        self.renderer.flush_all(camera=self.camera)
        self.ui.frame(dt)
        self.window.end_drawing()
        self.mouse.update(dt)
        self.input.update(dt)

    def _finalize_project_load(
        self,
        scan_result: object,
        *,
        reason: str,
        failed_configs_changed: bool,
    ) -> None:
        if failed_configs_changed:
            open_dirs = self.file_tree.open_dir_paths()
            self.file_tree.build(
                self.project_service.project_root,
                scan_result,  # type: ignore[arg-type]
                resolve_asset_id=self.assets.get_asset_id_by_path,
            )
            self.file_tree.restore_open_dirs(open_dirs)
        else:
            self.file_tree.bind_asset_ids(self.assets.get_asset_id_by_path)

        for tab in self.project_service.workspace.tabs:
            if isinstance(tab, ImageDocument):
                self.assets.rebind_image_document(tab)

        self.editor_screen.sync(self.file_tree)
        self._sync_project = True
        self.project_service.workspace.finish_load()
        status_msg = "Assets rescanned." if reason == "refresh" else "Assets loaded."
        if getattr(scan_result, "cancelled", False):
            status_msg = f"{status_msg} (cancelled)"
        self.project_service.ui.set_status(status_msg, status=StatusType.INFO)

    def _draw_ui(self) -> None:
        if not self.project_service.project_active:
            self.start_screen.draw()
            self._sync_project = False
        else:
            self.editor_screen.draw()

        self._assets_root_modal.draw()

    @property
    def ui(self) -> plyunit.ImGui:
        return self._ui

    def open_last_project(self) -> None:
        if self.project_service.global_.last_project is None:
            return
        self.project_service.workspace.scanning = True
        path_last_project = Path(self.project_service.global_.last_project)
        if not path_last_project.exists():
            logger.debug(
                "Cannot open last project: %s",
                self.project_service.global_.last_project,
            )
            self.project_service.global_.last_project = None
            self.project_service.global_.prune_missing()
            self.project_service.workspace.scanning = False
            return
        self.on_open_project_by_path(str(path_last_project))
        logger.info(
            "Opened last project: %s", self.project_service.global_.last_project
        )

    def on_unload(self) -> None:
        self.play_service.stop()
        self.scanner.cancel(wait=True)
        self.assets.cancel_staged_load(wait=True)
        self.jobs.shutdown(wait=self.jobs.pending_count > 0)
        self.jobs.pump()
        self.image_canvas.clear_preview()
        self.map_canvas.chunk_cache.dispose()
        self.log_service.detach_logger()
        self.project_service.save_global_config()
        if self.project_service.project_active:
            self.documents.store_active_camera(immediate=True)
            self.metadata.flush_all()
            self.project_service.save()

    def _finish_open_project(
        self,
        path: Path,
        *,
        initial_assets_root: str | None = None,
        status_message: str | None = None,
    ) -> None:
        try:
            self.open_project(path, initial_assets_root=initial_assets_root)
        except (ProjectError, OSError) as exc:
            logger.exception("Failed to open project %s", path)
            self.scanner.cancel(wait=False)
            self.assets.cancel_staged_load(wait=False)
            self.project_service.project_active = False
            self.project_service.workspace.finish_load()
            self._sync_project = False
            self.start_screen.error = f"Failed to open project '{path.name}': {exc}"
            return

        self.start_screen.error = ""
        if status_message is not None:
            self.project_service.ui.set_status(status_message)
        else:
            proj_name = self.project_service.project.name
            suffix = (
                " (.ply-editor scaffold created)"
                if self.project_service.project_created_at
                else ""
            )
            self.project_service.ui.set_status(
                f"Project '{proj_name}' opened; scanning assets...{suffix}"
            )

    def _request_open_project(
        self,
        path: Path,
        *,
        status_message: str | None = None,
    ) -> None:
        target = Path(path).expanduser()
        is_new = (
            target.is_dir()
            and not (target.resolve() / limits.PROJECT_DIR_NAME).is_dir()
        )
        if is_new:
            self.project_service.workspace.scanning = False
            self._assets_root_modal.open(
                target,
                lambda root, assets_root: self._finish_open_project(
                    root,
                    initial_assets_root=assets_root,
                ),
            )
            return
        self._finish_open_project(target, status_message=status_message)

    def on_open_project_folder(self) -> None:
        path = ask_project_folder()
        if not path:
            return
        self._request_open_project(Path(path))

    def on_open_project_by_path(self, path: str) -> None:
        self._request_open_project(
            Path(path), status_message=f"Opened project: {Path(path).name}"
        )

    def on_save(self) -> None:
        """Single APP_SAVE handler: saves active document and project configs."""
        if not self.project_service.project_active:
            return
        has_active = self.project_service.workspace.active is not None
        self.documents.store_active_camera(immediate=True)
        self.metadata.flush_all()
        saved_doc = self.documents.save_active()
        self.project_service.save()
        if has_active and not saved_doc:
            self.project_service.mark_dirty()
        elif not has_active:
            self.project_service.ui.set_status("Saved")

    def on_save_as(self) -> None:
        if not self.project_service.project_active:
            return
        self.documents.save_active_as()

    def on_new_map(self, initial_dir: Path | None = None) -> None:
        if not self.project_service.project_active:
            return
        self.documents.on_new_map(initial_dir)

    def on_open_map(self, path: str | Path | None = None) -> None:
        if not self.project_service.project_active:
            return
        self.documents.on_open_map(path)

    def on_explorer_reveal(self, path: Path) -> None:
        try:
            _reveal_in_file_explorer(Path(path))
        except Exception as exc:
            logger.exception("Failed to reveal path %s", path)
            self.project_service.ui.set_status(
                f"Failed to open Explorer: {exc}", StatusType.ERROR
            )

    def on_delete_map_confirmed(self, path: Path) -> None:
        target = Path(path).resolve()
        self.documents.close_tabs_for_path(target)
        try:
            if target.exists():
                target.unlink()
        except OSError as exc:
            logger.exception("Failed to delete map %s", target)
            self.project_service.ui.set_status(
                f"Delete failed: {exc}", StatusType.ERROR
            )
            return
        self.metadata.delete_map(target, session_id="")
        self.project_service.ui.set_status(f"Deleted {target.name}.", StatusType.INFO)
        self.on_refresh_assets()

    def on_add_tiles_requested(self, asset_ids: list[str]) -> None:
        self.editor_screen.tileset_palette_panel.add_asset_ids(asset_ids)

    def on_play_toggle(self) -> None:
        if not self.project_service.project_active:
            self.project_service.ui.set_status(
                "Open a project first to play.", StatusType.WARNING
            )
            return
        entry_script = self.project_service.project_root / "main.py"
        if self.play_service.is_running:
            self.play_service.stop()
            self.project_service.ui.set_status("Game stopped.", StatusType.INFO)
            return
        if not entry_script.is_file():
            self.editor_screen.show_console = True
            self.project_service.ui.set_status(
                f"Cannot play: missing {entry_script.name} in project root.",
                StatusType.WARNING,
            )
            self.log_service.append(
                levelno=logging.WARNING,
                level="WARNING",
                logger_name="play",
                message=f"Entry script not found: {entry_script}",
            )
            return
        started = self.play_service.start(
            entry_script, cwd=self.project_service.project_root
        )
        if started:
            self.project_service.ui.set_status("Playing project...", StatusType.INFO)
        else:
            self.editor_screen.show_console = True
            self.project_service.ui.set_status(
                "Failed to launch project. See Console.", StatusType.ERROR
            )

    def _active_map(self) -> MapDocument | None:
        doc = self.project_service.workspace.active
        return doc if isinstance(doc, MapDocument) else None

    def on_edit_copy(self) -> None:
        doc = self._active_map()
        if doc is None:
            return
        if doc.selected_tiles_rect is not None:
            layer_id = doc.ensure_active_layer()
            if self.clipboard.copy_tiles(doc, layer_id, doc.selected_tiles_rect):
                _, _, w, h = doc.selected_tiles_rect
                self.project_service.ui.set_status(
                    f"Copied {w}x{h} tiles.", StatusType.INFO
                )
        elif doc.selected_object_indices and self.clipboard.copy_objects(
            doc, doc.selected_object_indices
        ):
            self.project_service.ui.set_status(
                f"Copied {len(doc.selected_object_indices)} object(s).",
                StatusType.INFO,
            )

    def on_edit_cut(self) -> None:
        doc = self._active_map()
        if doc is None:
            return
        self.on_edit_copy()
        self.on_edit_delete()

    def on_edit_paste(self) -> None:
        doc = self._active_map()
        if doc is None or not self.clipboard.has_content:
            return
        if self.clipboard.last_kind == "tiles" and self.clipboard.has_tiles:
            target = self.map_canvas.hovered_cell
            if target is None and doc.selected_tiles_rect is not None:
                target = (doc.selected_tiles_rect[0], doc.selected_tiles_rect[1])
            if target is None:
                target = (0, 0)
            cmd = self.clipboard.paste_tiles_at(doc, target[0], target[1])
            if cmd is not None:
                self.history.execute(cmd)
                self.project_service.ui.set_status("Pasted tiles.", StatusType.INFO)
        elif self.clipboard.has_objects:
            cmd = self.clipboard.paste_objects(doc)
            if cmd is not None:
                self.history.execute(cmd)
                self.project_service.ui.set_status(
                    f"Pasted {len(cmd.objects)} object(s).", StatusType.INFO
                )

    def on_edit_duplicate(self) -> None:
        doc = self._active_map()
        if doc is None:
            return
        if doc.selected_object_indices:
            tw, th = doc.settings.tile_size
            clones = [
                doc.objects[i].clone()
                for i in sorted(set(doc.selected_object_indices))
                if 0 <= i < len(doc.objects)
            ]
            for c in clones:
                c.world_x += float(tw)
                c.world_y += float(th)
            if clones:
                self.history.execute(
                    PasteObjectsCommand(
                        doc=doc, objects=clones, label="Duplicate Objects"
                    )
                )
                self.project_service.ui.set_status(
                    f"Duplicated {len(clones)} object(s).", StatusType.INFO
                )
        elif doc.selected_tiles_rect is not None:
            x0, y0, w, h = doc.selected_tiles_rect
            layer_id = doc.ensure_active_layer()
            changes: dict[tuple[str, int, int], tuple[int, int]] = {}
            for dy in range(h):
                for dx in range(w):
                    src_gid = doc.get_tile(layer_id, x0 + dx, y0 + dy)
                    dest_gx, dest_gy = x0 + w + dx, y0 + dy
                    old_gid = doc.get_tile(layer_id, dest_gx, dest_gy)
                    if old_gid != src_gid:
                        changes[(layer_id, dest_gx, dest_gy)] = (old_gid, src_gid)
            if changes:
                self.history.execute(
                    PaintTilesCommand(doc=doc, changes=changes, label="Duplicate Tiles")
                )
                doc.selected_tiles_rect = (x0 + w, y0, w, h)
                self.project_service.ui.set_status(
                    f"Duplicated {w}x{h} tiles.", StatusType.INFO
                )

    def on_edit_delete(self) -> None:
        doc = self._active_map()
        if doc is None:
            return
        if doc.selected_object_indices:
            count = len(doc.selected_object_indices)
            self.history.execute(
                DeleteObjectsCommand(doc=doc, indices=list(doc.selected_object_indices))
            )
            self.project_service.ui.set_status(
                f"Deleted {count} object(s).", StatusType.INFO
            )
        elif doc.selected_tiles_rect is not None:
            x0, y0, w, h = doc.selected_tiles_rect
            layer_id = doc.ensure_active_layer()
            changes: dict[tuple[str, int, int], tuple[int, int]] = {}
            for dy in range(h):
                for dx in range(w):
                    old_gid = doc.get_tile(layer_id, x0 + dx, y0 + dy)
                    if old_gid != 0:
                        changes[(layer_id, x0 + dx, y0 + dy)] = (old_gid, 0)
            if changes:
                self.history.execute(
                    PaintTilesCommand(doc=doc, changes=changes, label="Clear Tiles")
                )
                self.project_service.ui.set_status(
                    f"Cleared {len(changes)} tile(s).", StatusType.INFO
                )

    def on_refresh_assets(self) -> None:
        if (
            not self.project_service.project_active
            or self.project_service.workspace.is_loading
        ):
            return
        self.assets.cancel_staged_load(wait=False)
        self.image_canvas.clear_preview()
        self.file_tree.reset()
        self.editor_screen.sync(self.file_tree)
        self.scanner.start(
            self.project_service.project_root,
            self.project_service.excludes,
            reason="refresh",
        )

    def on_toggle_theme(self) -> None:
        self.project_service.global_.theme = (
            "light" if self.project_service.global_.is_dark_theme else "dark"
        )
        apply_theme(
            dark=self.project_service.global_.is_dark_theme,
            ui_config=self.project_service.global_.ui,
        )
        self.project_service.save_global_config()

    def open_project(
        self,
        path: Path,
        *,
        initial_assets_root: str | None = None,
    ) -> None:
        self.play_service.stop()
        self.scanner.cancel(wait=False)
        self.assets.cancel_staged_load(wait=False)
        prev_root = (
            self.project_service.project_root
            if self.project_service.project_active
            else None
        )
        if self.project_service.project_active:
            self.documents.store_active_camera(immediate=True)
            self.metadata.flush_all()
        self.project_service.open_project(path, initial_assets_root=initial_assets_root)
        self.metadata.clear_caches()
        root = self.project_service.project_root

        if prev_root != root:
            self.project_service.workspace.close_all()
            self.map_canvas.chunk_cache.dispose()
        self.image_canvas.clear_preview()
        self.assets.clear_all()
        self.assets.set_assets_path(root)
        self.history.clear()
        self.clipboard.clear()
        self.file_tree.reset()
        self.editor_screen.sync(self.file_tree)
        self._sync_project = True

        logger.info("Project opened: %s", root)
        self.scanner.start(
            self.project_service.project_root, self.project_service.excludes
        )

    def on_close_project(self) -> None:
        self.play_service.stop()
        self.scanner.cancel(wait=False)
        self.assets.cancel_staged_load(wait=False)
        if self.project_service.project_active:
            self.documents.store_active_camera(immediate=True)
            self.metadata.flush_all()
        self.project_service.workspace.close_all()
        self.project_service.close_project()
        self.project_service.workspace.finish_load()
        self._sync_project = False
        self.metadata.clear_caches()
        self.image_canvas.clear_preview()
        self.map_canvas.chunk_cache.dispose()
        self.assets.clear_all()
        self.file_tree.reset()
        self.history.clear()
        self.clipboard.clear()


def main() -> None:
    """Bootstrap and launch the editor."""
    global_cfg = ProjectService(
        global_config_path=paths.GLOBAL_CONFIG_PATH
    ).load_global_config()

    app = plyunit.init(
        EditorApp(),
        plyunit.AppConfig(
            title=f"{limits.APP_NAME} v{limits.APP_VERSION}",
            assets_path=paths.DATA_PATH,
            window_width=global_cfg.window_width,
            window_height=global_cfg.window_height,
            target_fps=limits.TARGET_FPS,
            fixed_update_hz=60,
            max_frame_delta_time=0.25,
            max_substeps_per_frame=5,
            log_level="DEBUG",
            log_file_path="./logs/editor.log",
            graphics=plyunit.GraphicsConfig(
                display_mode=plyunit.DisplayMode.WINDOWED,
                scale_mode=plyunit.ScaleMode.LETTERBOX,
                vsync=True,
                resizable=True,
                letterbox_color=global_cfg.ui.color_u8(global_cfg.theme, "bg"),
                map_mouse=True,
            ),
            imgui=plyunit.ImGuiConfig(
                enabled=True,
                dark_style=True,
                no_ini=True,
            ),
        ),
        asset=lambda _app: AssetService(),
    )
    load_font(global_cfg.ui.font, paths.DATA_PATH)
    app.run()
