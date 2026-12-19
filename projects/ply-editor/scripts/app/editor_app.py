"""Composition root and bootstrap entry point for ply-editor."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

import pyray as pr
from imgui_bundle import hello_imgui, imgui

import plyunit
from scripts.app import paths, registration
from scripts.core import events, limits
from scripts.core.commands.delete_node import DeleteNodeCommand
from scripts.core.models.document import DocumentKind
from scripts.core.models.ui import StatusType
from scripts.core.node_ref import NodeRef
from scripts.editor_nodes.animation_canvas import AnimationCanvas
from scripts.editor_nodes.editor_camera import CameraCanvas2D
from scripts.editor_nodes.gizmos.resize import ResizeGizmo
from scripts.editor_nodes.gizmos.translate import TranslateGizmo
from scripts.editor_nodes.grid import EditorGrid
from scripts.editor_nodes.image_canvas import ImageCanvas
from scripts.editor_nodes.map_canvas import MapCanvas
from scripts.editor_nodes.region_overlay import RegionOverlay
from scripts.services.asset_service import AssetService
from scripts.services.clipboard_service import ClipboardService
from scripts.services.dialog_service import ask_project_folder
from scripts.services.document_service import DocumentService
from scripts.services.editor_state_service import EditorStateService
from scripts.services.file_tree_service import FileTree
from scripts.services.history_service import HistoryService
from scripts.services.job_service import JobService
from scripts.services.log_service import LogService
from scripts.services.play_service import PlayService
from scripts.services.project_service import ProjectService
from scripts.services.scan_service import ScanWorker
from scripts.services.scene_gateway import SceneGateway
from scripts.services.selection_service import SelectionService
from scripts.services.workspace_service import WorkspaceService
from scripts.ui.framework.theme import apply_theme
from scripts.ui.screens.editor_screen import EditorScreen
from scripts.ui.screens.start_screen import StartScreen

if TYPE_CHECKING:
    from scripts.core.models.settings import UIFontConfig

__all__ = ("EditorApp", "load_font", "main")

logger = logging.getLogger(__name__)


def load_font(font_cfg: UIFontConfig) -> imgui.ImFont:
    """Load the configured UI font and merge Font Awesome icons."""
    size = float(font_cfg.size)
    main_font = hello_imgui.load_font(
        str(font_cfg.resolve_path(paths.DATA_PATH)),
        size,
        hello_imgui.FontLoadingParams(),
    )

    icon_cfg = imgui.ImFontConfig()
    icon_cfg.glyph_min_advance_x = size * font_cfg.icon_advance_scale
    icon_params = hello_imgui.FontLoadingParams(
        merge_to_last_font=True,
        inside_assets=True,
        font_config=icon_cfg,
    )
    hello_imgui.load_font(
        str(font_cfg.resolve_icon_path(paths.DATA_PATH)), size, icon_params
    )
    return main_font


class EditorApp(plyunit.App):
    """Root application unit owning editor services, canvases, and wiring."""

    default_font: imgui.ImFont
    # pyrefly: ignore [bad-override-mutable-attribute]
    assets: AssetService

    def on_load(self) -> None:
        registration.register_editor_extensions()

        self.workspace_service = WorkspaceService()
        self.editor_state = EditorStateService()
        self.project_service = ProjectService(
            global_config_path=paths.GLOBAL_CONFIG_PATH,
            workspace=self.workspace_service.state,
            ui=self.editor_state.ui,
        )
        self.project_service.load_global_config()
        self.project_service.global_.prune_missing()
        self.project_service.save_global_config()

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
        self.camera.setup(self.config.window_width, self.config.window_height)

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

        # Core gateway & services
        self.log_service = LogService()
        self.log_service.attach_root_logger()
        self.scene_gateway = SceneGateway(self.scene_manager)
        self.history = HistoryService(self.scene_gateway, project=self.project_service)
        self.selection = SelectionService(self.scene_gateway)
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
        self.bus.subscribe(events.EDIT_PASTE, self.on_edit_paste)
        self.bus.subscribe(events.EDIT_DUPLICATE, self.on_edit_duplicate)
        self.bus.subscribe(events.EDIT_DELETE, self.on_edit_delete)

        # UI screens
        self.start_screen = StartScreen(self.project_service, self.bus)
        self.editor_screen = EditorScreen(
            self.project_service,
            self.bus,
            assets=self.assets,
            history=self.history,
            gateway=self.scene_gateway,
            selection=self.selection,
            clipboard=self.clipboard,
            play_service=self.play_service,
            log_service=self.log_service,
            editor_state=self.editor_state,
            file_tree=self.file_tree,
        )
        self.editor_screen.layout.apply_spacing(self.project_service.global_.ui.spacing)
        self._sync_project = False
        self._ui.add_draw(self._draw_ui)

        # Editor viewport nodes & document coordinator (explicit wiring)
        self.region_overlay = RegionOverlay()
        self.image_canvas = ImageCanvas(self.region_overlay)
        self.image_canvas.bind(
            project=self.project_service,
            history=self.history,
            camera=self.camera,
            bus=self.bus,
            assets=self.assets,
            input_svc=self.input,
            mouse=self.mouse,
            viewport=self.editor_screen.layout,  # type: ignore[arg-type]
        )
        self.animation_canvas = AnimationCanvas()
        self.animation_canvas.bind(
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
            translate_gizmo=TranslateGizmo(),
            resize_gizmo=ResizeGizmo(),
        )
        self.map_canvas.bind(
            project=self.project_service,
            gateway=self.scene_gateway,
            selection=self.selection,
            history=self.history,
            camera=self.camera,
            bus=self.bus,
            assets=self.assets,
            input_svc=self.input,
            mouse=self.mouse,
            viewport=self.editor_screen.layout,  # type: ignore[arg-type]
            editor_state=self.editor_state,
        )
        self.documents = DocumentService()
        self.documents.bind(
            project=self.project_service,
            assets=self.assets,
            bus=self.bus,
            camera=self.camera,
            image_canvas=self.image_canvas,
            animation_canvas=self.animation_canvas,
            map_canvas=self.map_canvas,
            scene_gateway=self.scene_gateway,
            selection=self.selection,
        )

        # Hotkeys
        self.mouse.emit_to_bus = False
        self.input.emit_to_bus = False
        self.input.map(
            "ctrl", pr.KeyboardKey.KEY_LEFT_CONTROL, pr.KeyboardKey.KEY_RIGHT_CONTROL
        )
        self.input.map(
            "shift", pr.KeyboardKey.KEY_LEFT_SHIFT, pr.KeyboardKey.KEY_RIGHT_SHIFT
        )
        self.input.map("space", pr.KeyboardKey.KEY_SPACE)
        self.input.map(events.APP_SAVE, pr.KeyboardKey.KEY_S)

        self.open_last_project()

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        self.camera.update(self.window.unscaled_dt)
        self.jobs.pump()
        exit_code = self.play_service.poll_status()
        if exit_code is not None:
            status = StatusType.INFO if exit_code == 0 else StatusType.WARNING
            self.project_service.ui.set_status(
                f"Game exited (code {exit_code})", status=status
            )

        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background(
            self.project_service.global_.ui.color_u8(
                self.project_service.global_.theme, "bg"
            )
        )

        scan_result = self.scanner.poll()
        if scan_result is not None:
            self.assets.load_from_scan(scan_result)
            self.file_tree.build(
                self.project_service.project_root,
                scan_result,
                resolve_asset_id=self.assets.get_asset_id_by_path,
            )
            status_msg = (
                "Assets rescanned."
                if self.scanner.last_reason == "refresh"
                else "Assets loaded."
            )
            if scan_result.cancelled:
                status_msg = f"{status_msg} (cancelled)"
            self.project_service.ui.set_status(status_msg, status=StatusType.INFO)

        if self.project_service.project_active:
            if not self.project_service.workspace.scanning and not self._sync_project:
                self.editor_screen.sync(self.file_tree)
                self._sync_project = True

            outside_viewport = not self.editor_screen.layout.viewport.contains(
                float(pr.get_mouse_x()), float(pr.get_mouse_y())
            )
            wants_mouse = self.ui.want_capture_mouse() or outside_viewport
            wants_keyboard = self.ui.want_capture_keyboard()

            if (
                not wants_keyboard
                and self.input.is_down("ctrl")
                and not self.input.is_down("shift")
                and self.input.is_pressed(events.APP_SAVE)
            ):
                self.bus.publish(events.APP_SAVE)
            self.documents.update(
                dt, imgui_wants_mouse=wants_mouse, imgui_wants_keyboard=wants_keyboard
            )

        self.scene_manager.render(self.renderer)
        self.documents.render_submit(self.renderer)
        self.renderer.flush_all(camera=self.camera)
        self.ui.frame(dt)
        self.window.end_drawing()
        self.mouse.update(dt)
        self.input.update(dt)

    def _draw_ui(self) -> None:
        if (
            not self.project_service.project_active
            and self.project_service.global_.last_project is None
        ):
            self.start_screen.draw()
            self._sync_project = False
            return

        if self._sync_project and self.project_service.project_active:
            self.editor_screen.draw()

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
        self.scanner.cancel()
        self.jobs.shutdown(wait=False)
        self.image_canvas.clear_preview()
        self.log_service.detach_logger()
        self.project_service.save_global_config()
        if self.project_service.project_active:
            self.project_service.save()

    def on_open_project_folder(self) -> None:
        path = ask_project_folder()
        if not path:
            return
        self.open_project(Path(path))
        self.project_service.ui.set_status(
            f"Project '{self.project_service.project.name}' opened; scanning assets..."
            + (
                " (.ply-editor scaffold created)"
                if self.project_service.project_created_at
                else ""
            )
        )

    def on_open_project_by_path(self, path: str) -> None:
        self.open_project(Path(path))
        self.project_service.ui.set_status("Open last project")

    def on_save(self) -> None:
        """Single APP_SAVE handler: saves active document and project configs."""
        if not self.project_service.project_active:
            return
        has_active = self.project_service.workspace.active is not None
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

    def _is_map_active(self) -> bool:
        doc = self.project_service.workspace.active
        return doc is not None and doc.kind is DocumentKind.MAP

    def on_edit_copy(self) -> None:
        if not self._is_map_active():
            return
        refs = list(self.selection.refs())
        if refs and self.clipboard.copy(refs, self.scene_gateway):
            self.project_service.ui.set_status(
                f"Copied {len(refs)} node(s).", StatusType.INFO
            )

    def on_edit_paste(self) -> None:
        if not self._is_map_active() or not self.clipboard.has_content:
            return
        primary = self.selection.primary()
        parent = NodeRef(primary.uid) if primary is not None else None
        pasted = self.clipboard.paste(self.scene_gateway, self.history, parent=parent)
        if pasted:
            self.selection.set(pasted)
            self.project_service.ui.set_status(
                f"Pasted {len(pasted)} node(s).", StatusType.INFO
            )

    def on_edit_duplicate(self) -> None:
        if not self._is_map_active():
            return
        refs = list(self.selection.refs())
        if not refs:
            return
        duped = self.clipboard.duplicate(refs, self.scene_gateway, self.history)
        if duped:
            self.selection.set(duped)
            self.project_service.ui.set_status(
                f"Duplicated {len(duped)} node(s).", StatusType.INFO
            )

    def on_edit_delete(self) -> None:
        if not self._is_map_active():
            return
        primary = self.selection.primary()
        if primary is None:
            return
        editor_node = self.scene_gateway.find_editor(primary.uid)
        if editor_node is None:
            return
        parent_ref = (
            NodeRef(editor_node.parent_uid)
            if editor_node.parent_uid is not None
            else None
        )
        idx = self.scene_gateway.sibling_index(editor_node.uid)
        self.history.execute(
            DeleteNodeCommand(
                ref=NodeRef(editor_node.uid),
                kind=editor_node.kind,
                parent=parent_ref,
                index=idx,
                label=f"Delete {editor_node.name}",
            )
        )
        self.selection.prune()
        self.project_service.ui.set_status(
            f"Deleted {editor_node.name}.", StatusType.INFO
        )

    def on_refresh_assets(self) -> None:
        if not self.project_service.project_active:
            return
        self.image_canvas.clear_preview()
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

    def open_project(self, path: Path) -> None:
        self.play_service.stop()
        self.scanner.cancel()
        self.project_service.open_project(path)
        root = self.project_service.project_root

        self.image_canvas.clear_preview()
        self.assets.clear_all()
        self.assets.set_assets_path(root)
        self.scene_gateway.clear()
        self.selection.clear()
        self.history.clear()
        if self.file_tree.root_path != root:
            self.file_tree.reset()

        logger.info("Project opened: %s", root)
        self.scanner.start(
            self.project_service.project_root, self.project_service.excludes
        )

    def on_close_project(self) -> None:
        self.play_service.stop()
        self.project_service.close_project()
        self.scanner.cancel()
        self.image_canvas.clear_preview()
        self.assets.clear_all()
        self.file_tree.reset()
        self.scene_gateway.clear()
        self.selection.clear()
        self.history.clear()


def main() -> None:
    """Bootstrap and launch the editor."""
    global_cfg = ProjectService(
        global_config_path=paths.GLOBAL_CONFIG_PATH
    ).load_global_config()

    app = plyunit.init(
        EditorApp(),
        plyunit.AppConfig(
            title=limits.APP_NAME,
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
    app.default_font = load_font(global_cfg.ui.font)
    app.run()
