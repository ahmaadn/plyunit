from __future__ import annotations

import logging
from pathlib import Path

import pyray as pr
from imgui_bundle import imgui

import plyunit
from scripts import constants as const
from scripts.app import events
from scripts.app.context import Context
from scripts.services.assets import Assets
from scripts.services.camera import CameraCanvas2D
from scripts.services.dialogs import ask_project_folder
from scripts.services.file_tree import FileTree
from scripts.services.main_content import MainContent
from scripts.services.scan_worker import ScanWorker
from scripts.state.ui import StatusType
from scripts.ui.screens.editor_screen import EditorScreen
from scripts.ui.screens.start_screen import StartScreen
from scripts.ui.theme import apply_theme

logger = logging.getLogger(__name__)


class EditorApp(plyunit.App):
    """Root application unit owning the editor's services and wiring.

    Attributes:
        default_font: The main ImGui font, installed after boot.
        bus: The editor event bus (the intent dispatcher).
        shell: The ImGui chrome layer.
        project: The currently opened project.
        scanner: The background scan coordinator.
    """

    default_font: imgui.ImFont
    # pyrefly: ignore [bad-override-mutable-attribute]
    assets: Assets

    def on_load(self) -> None:
        """Build state, services, and UI wiring; restore last project."""
        self.ctx = Context()
        self.ctx.load_global_config()
        self.ctx.global_.prune_missing()
        self.ctx.save_global_config()

        # 1. Shared state, complete at construction.
        self.bus = plyunit.EventBus()
        # 2. Engine pieces.
        self.mouse = plyunit.Mouse()
        self.input = plyunit.Input()
        # pyrefly: ignore [bad-override-mutable-attribute]
        self.camera: CameraCanvas2D = CameraCanvas2D(
            (
                const.CAMERA_VIRTUAL_WIDTH,
                const.CAMERA_VIRTUAL_HEIGHT,
            ),
            position=(0.0, 0.0),
            zoom=2.0,
        )
        assert self.config is not None
        self.camera.setup(self.config.window_width, self.config.window_height)
        self.renderer.create_pass(
            "world",
            order=0,
            min_layer=0,
            max_layer=799,
            screen_space=False,
        )
        self.renderer.create_pass(
            "ui",
            order=10,
            min_layer=800,
            max_layer=999,
            screen_space=True,
        )
        ui = self.one_or_none("@ImGui", scope="global")
        if ui is None:
            raise RuntimeError("Install ImGui")
        self._ui = ui
        apply_theme(
            dark=self.ctx.global_.is_dark_theme,
            ui_config=self.ctx.global_.ui,
        )

        # 3. Services; must exist before the UI layer builds panels.
        self.file_tree = FileTree()
        self.scanner = ScanWorker()

        # Event sub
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

        # 5. UI layer: attaches the draw callback and builds panels.
        self.start_screen = StartScreen(self.ctx, self.bus)
        self.editor_screen = EditorScreen(self.ctx, self.bus)
        self.editor_screen.layout.apply_spacing(self.ctx.global_.ui.spacing)
        self._sync_project = False
        self._ui.add_draw(self._draw_ui)

        self.main_content = MainContent()

        # Hotkeys.
        self.mouse.emit_to_bus = False
        self.input.emit_to_bus = False
        self.input.map(
            "ctrl", pr.KeyboardKey.KEY_LEFT_CONTROL, pr.KeyboardKey.KEY_RIGHT_CONTROL
        )
        self.input.map("space", pr.KeyboardKey.KEY_SPACE)
        self.input.map(events.APP_SAVE, pr.KeyboardKey.KEY_S)

        # 6. Session restore.
        self.open_last_project()

    def fixed_update(self, dt: float, step: int) -> None:
        """Advance the scene at a fixed rate."""
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        """Run the frame render pipeline (fully user-owned)."""
        self.camera.update(self.window.unscaled_dt)
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background(
            self.ctx.global_.ui.color_u8(self.ctx.global_.theme, "bg")
        )

        # Main-thread editor work: apply finished background scans
        # before the UI draws, so this frame already sees fresh state.
        scan_result = self.scanner.poll()
        if scan_result is not None:
            self.assets.load_from_scan(scan_result)
            self.file_tree.build(
                self.ctx.project_root,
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
            self.ctx.ui.set_status(status_msg, status=StatusType.INFO)

        if self.ctx.project_active:
            if not self.ctx.workspace.scanning and not self._sync_project:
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
                and self.input.is_pressed(events.APP_SAVE)
            ):
                self.bus.publish(events.APP_SAVE)
            self.main_content.update(
                dt, imgui_wants_mouse=wants_mouse, imgui_wants_keyboard=wants_keyboard
            )

        self.scene_manager.render(self.renderer)
        self.main_content.render_submit(self.renderer)
        self.renderer.flush_all(camera=self.camera)
        self.ui.frame(dt)
        self.window.end_drawing()
        self.mouse.update(dt)
        self.input.update(dt)

    def _draw_ui(self) -> None:
        """Draw one full editor chrome frame."""
        if not self.ctx.project_active and self.ctx.global_.last_project is None:
            self.start_screen.draw()
            self._sync_project = False
            return

        if self._sync_project and self.ctx.project_active:
            self.editor_screen.draw()

    @property
    def ui(self) -> plyunit.ImGui:
        """The engine ``ImGui`` service (draw callbacks, capture queries)."""
        return self._ui

    def open_last_project(self) -> None:
        """Reopen the project recorded as most recently used.

        Does nothing when no last project is recorded. When the recorded
        folder no longer exists, it is cleared and pruned from the
        recent list instead of being opened.
        """
        if self.ctx.global_.last_project is None:
            return

        self.ctx.workspace.scanning = True
        path_last_project = Path(self.ctx.global_.last_project)
        if not path_last_project.exists():
            logger.debug(f"Cannot open last project : {self.ctx.global_.last_project}")
            self.ctx.global_.last_project = None
            self.ctx.global_.prune_missing()
            self.ctx.workspace.scanning = False
            return

        self.on_open_project_by_path(str(path_last_project))
        logger.info(f"Open last project : {self.ctx.global_.last_project}")

    def on_unload(self):
        """Stop the background scan and persist everything on shutdown."""
        self.scanner.cancel()
        self.main_content.image_canvas.clear_preview()
        self.ctx.save_global_config()
        if self.ctx.project_active:
            self.ctx.save()

    def on_open_project_folder(self) -> None:
        """Ask for a folder, open it as the project, and start scanning."""
        path = ask_project_folder()
        if not path:
            return

        self.open_project(Path(path))
        self.ctx.ui.set_status(
            f"Project '{self.ctx.project.name}' dibuka; memindai aset..."
            + (" (scaffold .ply-editor dibuat)" if self.ctx.project_created_at else "")
        )

    def on_open_project_by_path(self, path: str) -> None:
        """Open a known folder as the project and start scanning."""
        self.open_project(Path(path))
        self.ctx.ui.set_status("Open last project")

    def on_save(self) -> None:
        """Persist the global config and the open project."""
        if not self.ctx.project_active:
            return

        self.ctx.save()
        self.ctx.ui.set_status("Berhasil disimpan")

    def on_save_as(self) -> None:
        """Save-as is not implemented yet."""
        self.ctx.ui.set_status("Simpan Sebagai belum tersedia", StatusType.WARNING)

    def on_new_map(self) -> None:
        """Map creation is not implemented yet."""
        self.ctx.ui.set_status("Map Baru belum tersedia", StatusType.WARNING)

    def on_open_map(self) -> None:
        """Opening a map document is not implemented yet."""
        self.ctx.ui.set_status("Buka Map belum tersedia", StatusType.WARNING)

    def on_refresh_assets(self) -> None:
        """Rescan the current project's assets."""
        if not self.ctx.project_active:
            return
        self.main_content.image_canvas.clear_preview()
        self.scanner.start(self.ctx.project_root, self.ctx.excludes, reason="refresh")

    def on_toggle_theme(self) -> None:
        """Toggle between dark and light UI themes and persist the choice."""
        self.ctx.global_.theme = "light" if self.ctx.global_.is_dark_theme else "dark"
        apply_theme(
            dark=self.ctx.global_.is_dark_theme,
            ui_config=self.ctx.global_.ui,
        )
        self.ctx.save_global_config()

    def open_project(self, path: Path) -> None:
        """Open ``path`` as the project and start the background scan."""
        self.scanner.cancel()
        self.ctx.open_project(path)
        root = self.ctx.project_root

        assets = self.one("@Assets")
        self.main_content.image_canvas.clear_preview()
        assets.clear_all()
        assets.set_assets_path(root)

        # A different project's tree is invalid from this moment on.
        file_tree = self.one("@FileTree")
        if file_tree.root_path != root:
            file_tree.reset()

        logger.info(f"Project dibuka: {root}")
        self.scanner.start(self.ctx.project_root, self.ctx.excludes)

    def on_close_project(self) -> None:
        """Save the open project, then drop it from the session."""
        self.ctx.close_project()

        self.scanner.cancel()
        self.main_content.image_canvas.clear_preview()
        self.assets.clear_all()
        self.file_tree.reset()
