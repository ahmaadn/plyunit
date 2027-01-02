"""Main editor screen hosting menus, sidebars, tabs, viewport, and bottom panels."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.commands.animation_commands import DeleteFrameCommand
from scripts.core.models.animation_document import AnimationDocument
from scripts.core.models.asset_document import ImageDocument
from scripts.core.models.document import DocumentKind
from scripts.core.models.map_document import MapDocument, MapTool
from scripts.core.models.tab_actions import TabAction, TabActionKind
from scripts.core.models.workspace import ProjectLoadPhase
from scripts.ui import widgets
from scripts.ui.framework import icons, imgui_ctx, text_utils, theme
from scripts.ui.framework.layout import SPLITTER_THICKNESS, DockLayout, Rect
from scripts.ui.menus.bar import MainMenuBar
from scripts.ui.panels.animation_properties import AnimationProperties
from scripts.ui.panels.animation_timeline import AnimationTimeline
from scripts.ui.panels.asset_browser import AssetBrowserPanel
from scripts.ui.panels.asset_properties import AssetProperties
from scripts.ui.panels.base import Panel
from scripts.ui.panels.console import ConsolePanel
from scripts.ui.panels.explorer import ExplorerPanel
from scripts.ui.panels.map_assets import MapAssetsPanel
from scripts.ui.panels.map_inspector import MapInspectorPanel
from scripts.ui.panels.map_layers import MapLayersPanel
from scripts.ui.panels.map_objects import MapObjectsPanel
from scripts.ui.panels.settings import SettingsPanel
from scripts.ui.panels.status_bar import StatusBar
from scripts.ui.panels.tabs import TabBar
from scripts.ui.panels.tileset_palette import TilesetPalettePanel
from scripts.ui.panels.viewport import ViewportPanel

if TYPE_CHECKING:
    import plyunit
    from scripts.core.models.editor_state import EditorStateService
    from scripts.services.assets import AssetService
    from scripts.services.editor_camera import CameraCanvas2D
    from scripts.services.history import HistoryService
    from scripts.services.jobs import JobService
    from scripts.services.logs import LogService
    from scripts.services.metadata import MetadataService
    from scripts.services.play import PlayService
    from scripts.services.project import ProjectService
    from scripts.utils.clipboard import ClipboardService
from scripts.utils.file_tree import FileTree

__all__ = ("EditorScreen",)

logger = logging.getLogger(__name__)

_TOOL_KEYS: tuple[tuple[imgui.Key, MapTool], ...] = (
    (imgui.Key.b, "paint"),
    (imgui.Key.e, "erase"),
    (imgui.Key.g, "fill"),
    (imgui.Key.r, "rect"),
    (imgui.Key.i, "eyedropper"),
    (imgui.Key.m, "select_tiles"),
    (imgui.Key.v, "select_object"),
)


class EditorScreen(Panel):
    """Composes the active editor chrome and map editor panels."""

    def __init__(
        self,
        ctx: ProjectService,
        bus: plyunit.EventBus,
        *,
        metadata: MetadataService,
        assets: AssetService,
        history: HistoryService,
        clipboard: ClipboardService,
        play_service: PlayService,
        log_service: LogService,
        editor_state: EditorStateService,
        jobs: JobService,
        camera: CameraCanvas2D,
        file_tree: FileTree,
        on_delete_map_confirmed: object = None,
    ) -> None:
        super().__init__(ctx, bus)
        self._metadata = metadata
        self._assets = assets
        self._history = history
        self._clipboard = clipboard
        self._play_service = play_service
        self._log_service = log_service
        self._editor_state = editor_state
        self._jobs = jobs
        self._on_delete_map_confirmed = on_delete_map_confirmed
        self.show_console: bool = False
        self._pending_bottom_tab: str | None = None

        self.layout = DockLayout()
        self.menus = MainMenuBar(
            ctx,
            bus,
            self.layout,
            metadata=metadata,
            history=history,
            clipboard=clipboard,
            play_service=play_service,
        )
        self.explorer = ExplorerPanel(ctx, bus)
        self.status = StatusBar(
            ctx, bus, self.layout, play_service=play_service, jobs=jobs
        )
        self.tab_bar = TabBar(ctx, bus)

        self.asset_property = AssetProperties(ctx, bus, assets=assets, history=history)
        self.animation_properties = AnimationProperties(
            ctx, bus, metadata=metadata, assets=assets, history=history
        )
        self.animation_timeline = AnimationTimeline(
            ctx, bus, metadata=metadata, assets=assets, history=history
        )

        self.asset_browser_panel = AssetBrowserPanel(
            project=ctx,
            bus=bus,
            file_tree=file_tree,
        )
        self.settings_panel = SettingsPanel(project=ctx, history=history)
        self.viewport_panel = ViewportPanel(
            project=ctx,
            metadata=metadata,
            bus=bus,
            editor_state=editor_state,
        )
        self.console_panel = ConsolePanel(log_service=log_service)

        self.map_layers_panel = MapLayersPanel(
            project=ctx, metadata=metadata, history=history, bus=bus
        )
        self.map_objects_panel = MapObjectsPanel(
            project=ctx, metadata=metadata, history=history, bus=bus, camera=camera
        )
        self.map_inspector_panel = MapInspectorPanel(
            project=ctx,
            metadata=metadata,
            history=history,
            assets=assets,
            clipboard=clipboard,
            editor_state=editor_state,
        )
        self.tileset_palette_panel = TilesetPalettePanel(
            project=ctx,
            metadata=metadata,
            assets=assets,
            history=history,
            bus=bus,
            editor_state=editor_state,
        )
        self.map_assets_panel = MapAssetsPanel(
            project=ctx,
            metadata=metadata,
            assets=assets,
            history=history,
            bus=bus,
            editor_state=editor_state,
        )

        self._close_confirm = widgets.ConfirmModal("tab_close_confirm_modal")
        self._delete_map_confirm = widgets.ConfirmModal("delete_map_confirm_modal")
        self.bus.subscribe(
            events.TAB_CLOSE_CONFIRM_REQUESTED,
            self._on_tab_close_confirm_requested,
        )
        self.bus.subscribe(
            events.EXPLORER_DELETE_MAP_REQUESTED,
            self._on_delete_map_requested,
        )
        self.bus.subscribe(events.APP_CONSOLE_TOGGLE, self._on_console_toggle)
        self.bus.subscribe(
            events.MAP_ASSETS_PANEL_TOGGLE, self._on_map_assets_panel_toggle
        )

    def _on_console_toggle(self) -> None:
        self.show_console = not self.show_console
        active_doc = self.ctx.workspace.active
        if (
            self.show_console
            and isinstance(active_doc, MapDocument)
            and active_doc.map_assets_visible
        ):
            self._pending_bottom_tab = "Console"

    def _on_map_assets_panel_toggle(self) -> None:
        active_doc = self.ctx.workspace.active
        if not isinstance(active_doc, MapDocument):
            return
        active_doc.map_assets_visible = not active_doc.map_assets_visible
        if active_doc.map_assets_visible and self.show_console:
            self._pending_bottom_tab = "Assets"
        self._metadata.update_map_state(
            active_doc.file_path,
            session_id=active_doc.session_id,
            map_assets_visible=active_doc.map_assets_visible,
        )

    def _on_delete_map_requested(self, path: Path) -> None:
        target = Path(path)

        def _confirm() -> None:
            if callable(self._on_delete_map_confirmed):
                self._on_delete_map_confirmed(target)

        self._delete_map_confirm.open(
            "Delete Map",
            f"Permanently delete '{target.name}' from disk?",
            "Delete",
            _confirm,
        )

    def sync(self, file_tree: FileTree) -> None:
        self._close_confirm.reset()
        self._delete_map_confirm.reset()
        self.explorer.sync_project(file_tree)
        self.asset_browser_panel.sync_file_tree(file_tree)

    def _loading_overlay_info(self) -> tuple[str, str, float | None]:
        workspace = self.ctx.workspace
        if workspace.load_phase is ProjectLoadPhase.LOADING_ASSETS:
            total = max(1, workspace.load_total)
            return (
                "Loading assets...",
                f"{workspace.load_done}/{workspace.load_total}",
                workspace.load_done / total,
            )
        return (
            "Scanning project...",
            f"{workspace.load_scanned_files} files",
            -1.0,
        )

    def draw(self) -> None:
        self.menus.show_console = self.show_console
        self.menus.draw()
        workspace = self.ctx.workspace
        is_loading = workspace.is_loading or workspace.scanning
        has_tabs = not workspace.is_empty
        active_doc = workspace.active
        is_anim = active_doc is not None and active_doc.kind is DocumentKind.ANIMATION
        show_map_assets = (
            isinstance(active_doc, MapDocument) and active_doc.map_assets_visible
        )
        show_bottom = is_anim or show_map_assets or self.show_console
        self.layout.show_bottom = show_bottom
        left, center, right = self.layout.compute(has_tabs=(has_tabs or show_bottom))

        if self.layout.show_left:
            self.draw_left_sidebar(left)

        if self.layout.show_tabs and has_tabs:
            self._draw_tab_bar(center)

        self._draw_viewport_overlay()

        if show_bottom and self.layout.bottom_rect.height > 0.0:
            with self.layout.fixed_window(
                "##bottom_drawer", self.layout.bottom_rect
            ) as bottom_open:
                if bottom_open:
                    with theme.disabled(is_loading):
                        if show_map_assets and self.show_console:
                            pending_tab = self._pending_bottom_tab
                            self._pending_bottom_tab = None
                            sel_flag = int(imgui.TabItemFlags_.set_selected)
                            assets_flags = sel_flag if pending_tab == "Assets" else 0
                            console_flags = sel_flag if pending_tab == "Console" else 0
                            with widgets.tab_bar("##bottom_tabs") as has_btabs:
                                if has_btabs:
                                    with widgets.tab_item(
                                        "Assets",
                                        tooltip="Map Texture Assets Browser",
                                        flags=assets_flags,
                                    ) as assets_open:
                                        if assets_open:
                                            self.map_assets_panel.draw_content()
                                    with widgets.tab_item(
                                        "Console",
                                        tooltip="Editor Log Console",
                                        flags=console_flags,
                                    ) as console_open:
                                        if console_open:
                                            self.console_panel.draw_content()
                        elif show_map_assets:
                            self._pending_bottom_tab = None
                            self.map_assets_panel.draw_content()
                        elif self.show_console:
                            self._pending_bottom_tab = None
                            self.console_panel.draw_content()
                        elif is_anim:
                            self._pending_bottom_tab = None
                            self.animation_timeline.draw()
            if is_loading and has_tabs:
                label, detail, progress = self._loading_overlay_info()
                br = self.layout.bottom_rect
                widgets.draw_panel_loading_overlay(
                    "##bottom_loading_overlay",
                    pos=(br.x, br.y),
                    size=(br.width, br.height),
                    label=label,
                    detail=detail,
                    progress=progress,
                )

        if self.layout.show_right:
            self.draw_right_sidebar(right)

        if self.layout.show_left:
            self.layout.draw_splitter("left", left, is_left=True)
        if self.layout.show_right:
            self.layout.draw_splitter("right", right, is_left=False)
        if show_bottom and self.layout.bottom_rect.height > 0.0:
            tabs_h = (
                self.layout.tab_bar_height
                if (self.layout.show_tabs and has_tabs)
                else 0.0
            )
            self.layout.draw_bottom_splitter(
                "bottom",
                self.layout.bottom_rect,
                avail_height=max(0.0, center.height - tabs_h),
            )

        if not is_loading:
            self._handle_history_shortcuts(active_doc)
            if isinstance(active_doc, AnimationDocument):
                self._handle_animation_shortcuts(active_doc)
            elif isinstance(active_doc, MapDocument):
                self._handle_map_shortcuts(active_doc)

        self.status.draw()
        self._close_confirm.draw()
        self._delete_map_confirm.draw()

    def _on_tab_close_confirm_requested(self, index: int) -> None:
        tabs = self.ctx.workspace.tabs
        if not (0 <= index < len(tabs)):
            return
        doc = tabs[index]

        def _confirm_close() -> None:
            current_tabs = self.ctx.workspace.tabs
            target_index = next(
                (i for i, tab in enumerate(current_tabs) if tab is doc),
                None,
            )
            if target_index is None:
                return
            self.bus.publish(
                events.TAB_ACTION_REQUEST,
                [TabAction(TabActionKind.CLOSE, target_index, force=True)],
            )

        self._close_confirm.open(
            "Unsaved Changes",
            f"'{doc.title}' has unsaved changes. Close without saving?",
            "Close Anyway",
            _confirm_close,
        )

    def _draw_tab_bar(self, rect: Rect) -> None:
        strip = Rect(
            rect.x,
            rect.y,
            rect.width,
            min(self.layout.tab_bar_height, rect.height),
        )
        with self.layout.fixed_window(
            "##center", strip, transparent=False, padding=False
        ) as opened:
            if not opened:
                return
            style = imgui.get_style()
            left_edge = (
                SPLITTER_THICKNESS
                if self.layout.show_left
                else style.window_border_size
            )
            pad_x = max(style.window_padding.x, left_edge + style.item_inner_spacing.x)
            pad_y = max(
                0.0, strip.height - imgui.get_frame_height() - style.window_border_size
            )
            imgui.set_cursor_pos(imgui.ImVec2(pad_x, pad_y))
            actions = self.tab_bar.draw() if self.tab_bar is not None else []

        if actions:
            self.bus.publish(events.TAB_ACTION_REQUEST, actions)

    def draw_left_sidebar(self, rect: Rect) -> None:
        is_loading = self.ctx.workspace.is_loading or self.ctx.workspace.scanning
        with self.layout.fixed_window("##sidebar_left", rect) as win_open:
            if not win_open:
                return
            with widgets.tab_bar("##left_tabs") as has_tabs:
                if not has_tabs:
                    return
                with widgets.tab_item(
                    icons.FOLDER_EXPLORER, tooltip="Explorer"
                ) as opened:
                    if opened:
                        self.explorer.draw()
                with widgets.tab_item(icons.ONION_SKIN, tooltip="Layers") as opened:
                    if opened:
                        with theme.disabled(is_loading):
                            self.map_layers_panel.draw_content()
                with widgets.tab_item(
                    icons.CHECKERBOARD, tooltip="Tileset Palette"
                ) as opened:
                    if opened:
                        with theme.disabled(is_loading):
                            self.tileset_palette_panel.draw_content()
                with widgets.tab_item(icons.CUBE, tooltip="Objects") as opened:
                    if opened:
                        with theme.disabled(is_loading):
                            self.map_objects_panel.draw_content()
                with widgets.tab_item(icons.IMAGE, tooltip="Assets") as opened:
                    if opened:
                        self.asset_browser_panel.draw_content()
                with widgets.tab_item(icons.SETTINGS, tooltip="Settings") as opened:
                    if opened:
                        self.settings_panel.draw_content()

    def _draw_viewport_overlay(self) -> None:
        vp = self.layout.viewport
        if vp.width <= 0.0 or vp.height <= 0.0:
            return

        workspace = self.ctx.workspace
        is_loading = workspace.is_loading or workspace.scanning
        if workspace.is_empty:
            flags = int(
                imgui.WindowFlags_.no_decoration
                | imgui.WindowFlags_.no_background
                | imgui.WindowFlags_.no_move
                | imgui.WindowFlags_.no_inputs
                | imgui.WindowFlags_.always_auto_resize
                | imgui.WindowFlags_.no_saved_settings
            )
            if is_loading:
                label, detail, progress = self._loading_overlay_info()
                bar_w = min(200.0, max(80.0, vp.width - 48.0))
                text_sz = imgui.calc_text_size(label)
                detail_sz = imgui.calc_text_size(detail)
                box_w = max(bar_w, text_sz.x, detail_sz.x)
                box_h = text_sz.y + 4.0 + detail_sz.y + 10.0 + 4.0
                pos = imgui.ImVec2(
                    vp.x + (vp.width - box_w) * 0.5,
                    vp.y + (vp.height - box_h) * 0.5,
                )
                imgui.set_next_window_pos(pos)
                with imgui_ctx.window("##viewport_loading_hint", None, flags) as (
                    expanded,
                    _,
                ):
                    if expanded:
                        imgui.set_cursor_pos_x(max(0.0, (box_w - text_sz.x) * 0.5))
                        imgui.text_unformatted(label)
                        imgui.set_cursor_pos_x(max(0.0, (box_w - detail_sz.x) * 0.5))
                        imgui.text_disabled(detail)
                        widgets.vspace(6.0)
                        imgui.set_cursor_pos_x(max(0.0, (box_w - bar_w) * 0.5))
                        widgets.loading_progress_bar(
                            progress if progress is not None else -1.0,
                            width=bar_w,
                            height=4.0,
                        )
                return

            if workspace.load_phase is ProjectLoadPhase.FAILED:
                msg = workspace.load_error or "Project scan failed; check log."
                text_size = imgui.calc_text_size(msg)
                pos = imgui.ImVec2(
                    vp.x + (vp.width - text_size.x) * 0.5,
                    vp.y + (vp.height - text_size.y) * 0.5,
                )
                imgui.set_next_window_pos(pos)
                with imgui_ctx.window("##viewport_error_hint", None, flags) as (
                    expanded,
                    _,
                ):
                    if expanded:
                        widgets.error_text(msg)
                return

            msg = "Select an image or map from the Explorer to begin."
            text_size = imgui.calc_text_size(msg)
            pos = imgui.ImVec2(
                vp.x + (vp.width - text_size.x) * 0.5,
                vp.y + (vp.height - text_size.y) * 0.5,
            )
            imgui.set_next_window_pos(pos)
            with imgui_ctx.window("##viewport_empty_hint", None, flags) as (
                expanded,
                _,
            ):
                if expanded:
                    imgui.text_disabled(msg)
            return

        if is_loading:
            label, detail, progress = self._loading_overlay_info()
            widgets.draw_panel_loading_overlay(
                "##viewport_loading_overlay",
                pos=(vp.x, vp.y),
                size=(vp.width, vp.height),
                label=label,
                detail=detail,
                progress=progress,
            )
            return

        margin = 10.0
        imgui.set_next_window_pos(
            imgui.ImVec2(vp.x + vp.width - margin, vp.y + margin),
            imgui.Cond_.always,
            imgui.ImVec2(1.0, 0.0),
        )
        flags = int(
            imgui.WindowFlags_.no_decoration
            | imgui.WindowFlags_.no_move
            | imgui.WindowFlags_.always_auto_resize
            | imgui.WindowFlags_.no_saved_settings
            | imgui.WindowFlags_.no_focus_on_appearing
            | imgui.WindowFlags_.no_nav
        )
        doc = self.ctx.workspace.active
        if isinstance(doc, MapDocument):
            with imgui_ctx.window("##viewport_toolbar", None, flags) as (expanded, _):
                if expanded:
                    self.viewport_panel.draw_content()
            return

        if isinstance(doc, AnimationDocument):
            with imgui_ctx.window("##viewport_toolbar", None, flags) as (expanded, _):
                if expanded:
                    if widgets.button("Fit", tooltip="Fit animation in viewport (F)"):
                        self.bus.publish(events.ANIMATION_FIT_REQUESTED)
                    imgui.same_line()
                    if widgets.button("1:1", tooltip="Zoom to 100%"):
                        self.bus.publish(events.ANIMATION_ZOOM_ACTUAL_REQUESTED)
                    imgui.same_line()
                    if widgets.toggle_icon_button(
                        doc.show_checkerboard,
                        icon_active=icons.CHECKERBOARD,
                        icon_inactive=icons.CHECKERBOARD,
                        id_suffix="vp_checker",
                        tooltip_active="Checkerboard: ON",
                        tooltip_inactive="Checkerboard: OFF",
                    ):
                        doc.show_checkerboard = not doc.show_checkerboard
                    imgui.same_line()
                    if widgets.toggle_icon_button(
                        doc.show_origin,
                        icon_active=icons.CROSSHAIR,
                        icon_inactive=icons.CROSSHAIR,
                        id_suffix="vp_origin",
                        tooltip_active="Origin (0,0) & Bounds: ON",
                        tooltip_inactive="Origin (0,0) & Bounds: OFF",
                    ):
                        doc.show_origin = not doc.show_origin
                    imgui.same_line()
                    if widgets.toggle_icon_button(
                        doc.onion_skin,
                        icon_active=icons.ONION_SKIN,
                        icon_inactive=icons.ONION_SKIN,
                        id_suffix="vp_onion",
                        tooltip_active="Onion Skin: ON",
                        tooltip_inactive="Onion Skin: OFF",
                    ):
                        doc.onion_skin = not doc.onion_skin

                    clip = doc.active_clip
                    if clip is not None and clip.paused:
                        imgui.same_line()
                        with theme.error_text():
                            imgui.text_unformatted("Paused by clip")
                    elif doc.is_playing:
                        imgui.same_line()
                        col = self.ctx.global_.ui.color_float(
                            self.ctx.global_.theme, "status_playing"
                        )
                        with theme.style_color(text=imgui.ImVec4(*col)):
                            imgui.text_unformatted("Playing")

                    imgui.same_line()
                    imgui.text_disabled(icons.INFO)
                    text_utils.set_tooltip(
                        "Scroll: zoom\n"
                        "Middle mouse or Alt + drag: pan\n"
                        "Space: Play / Pause\n"
                        "Left / Right: Step frame\n"
                        "F: Fit in viewport\n"
                        "Ctrl+Z / Ctrl+Y: Undo / Redo"
                    )
            return

        with imgui_ctx.window("##viewport_toolbar", None, flags) as (expanded, _):
            if expanded:
                if widgets.button("Fit", tooltip="Fit image in viewport"):
                    self.bus.publish(events.ASSET_FIT_REQUESTED)
                imgui.same_line()
                if widgets.button("1:1", tooltip="Zoom to 100%"):
                    self.bus.publish(events.ASSET_ZOOM_ACTUAL_REQUESTED)
                if isinstance(doc, ImageDocument):
                    imgui.same_line()
                    if widgets.toggle_icon_button(
                        doc.show_grid,
                        icon_active=icons.GRID,
                        icon_inactive=icons.GRID,
                        id_suffix="vp_asset_grid",
                        tooltip_active="Grid: ON",
                        tooltip_inactive="Grid: OFF",
                        transparent=not doc.show_grid,
                    ):
                        doc.show_grid = not doc.show_grid
                        self._metadata.update_asset_state(
                            doc.image_path,
                            session_id=doc.session_id,
                            show_grid=doc.show_grid,
                        )
                    imgui.same_line()
                    if widgets.toggle_icon_button(
                        doc.show_region_labels,
                        icon_active=icons.TAG,
                        icon_inactive=icons.TAG,
                        id_suffix="vp_asset_labels",
                        tooltip_active="Region Labels: ON",
                        tooltip_inactive="Region Labels: OFF",
                        transparent=not doc.show_region_labels,
                    ):
                        doc.show_region_labels = not doc.show_region_labels
                        self._metadata.update_asset_state(
                            doc.image_path,
                            session_id=doc.session_id,
                            show_region_labels=doc.show_region_labels,
                        )
                imgui.same_line()
                imgui.text_disabled(icons.INFO)
                text_utils.set_tooltip(
                    "Scroll: zoom\nMiddle mouse or Space + drag: pan"
                )

    def _shortcuts_blocked(self) -> bool:
        io = imgui.get_io()
        return (
            io.want_text_input
            or imgui.is_any_item_active()
            or imgui.is_popup_open("", int(imgui.PopupFlags_.any_popup_id))
        )

    def _handle_history_shortcuts(self, active_doc: object) -> None:
        _ = active_doc
        io = imgui.get_io()
        if not io.key_ctrl or self._shortcuts_blocked():
            return

        if imgui.is_key_pressed(imgui.Key.z, repeat=False):
            if io.key_shift:
                self._history.redo()
            else:
                self._history.undo()
        elif imgui.is_key_pressed(imgui.Key.y, repeat=False):
            self._history.redo()
        elif io.key_shift and imgui.is_key_pressed(imgui.Key.s, repeat=False):
            self.bus.publish(events.APP_SAVE_AS)
        elif imgui.is_key_pressed(imgui.Key.n, repeat=False):
            self.bus.publish(events.APP_NEW_MAP)

    def _handle_map_shortcuts(self, doc: MapDocument) -> None:
        _ = doc
        io = imgui.get_io()
        if self._shortcuts_blocked():
            return

        if io.key_ctrl:
            if imgui.is_key_pressed(imgui.Key.c, repeat=False):
                self.bus.publish(events.EDIT_COPY)
            elif imgui.is_key_pressed(imgui.Key.x, repeat=False):
                self.bus.publish(events.EDIT_CUT)
            elif imgui.is_key_pressed(imgui.Key.v, repeat=False):
                self.bus.publish(events.EDIT_PASTE)
            elif imgui.is_key_pressed(imgui.Key.d, repeat=False):
                self.bus.publish(events.EDIT_DUPLICATE)
            return

        if imgui.is_key_pressed(imgui.Key.delete, repeat=False):
            self.bus.publish(events.EDIT_DELETE)
        elif imgui.is_key_pressed(imgui.Key.f, repeat=False):
            self.bus.publish(events.MAP_FIT_REQUESTED)
        elif imgui.is_key_pressed(imgui.Key._1, repeat=False):
            self.bus.publish(events.MAP_ZOOM_ACTUAL_REQUESTED)
        else:
            for key, tool_id in _TOOL_KEYS:
                if imgui.is_key_pressed(key, repeat=False):
                    self._editor_state.active_tool = tool_id
                    self._metadata.update_map_state(
                        doc.file_path,
                        session_id=doc.session_id,
                        active_tool=tool_id,
                    )
                    self.bus.publish(events.MAP_TOOL_CHANGED, tool_id)
                    break

    def _handle_animation_shortcuts(self, doc: AnimationDocument) -> None:
        if self._shortcuts_blocked():
            return

        if imgui.is_key_pressed(imgui.Key.space, repeat=False):
            self.bus.publish(events.ANIMATION_PLAY_TOGGLE)
        elif imgui.is_key_pressed(imgui.Key.left_arrow, repeat=True):
            self.bus.publish(events.ANIMATION_STEP_FRAME, -1)
        elif imgui.is_key_pressed(imgui.Key.right_arrow, repeat=True):
            self.bus.publish(events.ANIMATION_STEP_FRAME, 1)
        elif imgui.is_key_pressed(imgui.Key.f, repeat=False):
            self.bus.publish(events.ANIMATION_FIT_REQUESTED)
        elif (
            imgui.is_key_pressed(imgui.Key.delete, repeat=False)
            and doc.selected_frame_index >= 0
            and doc.active_clip_name is not None
        ):
            self._history.execute(
                DeleteFrameCommand(doc, doc.active_clip_name, doc.selected_frame_index)
            )

    def draw_right_sidebar(self, rect: Rect) -> None:
        workspace = self.ctx.workspace
        is_loading = workspace.is_loading or workspace.scanning
        has_tabs = not workspace.is_empty
        with self.layout.fixed_window("##sidebar_right", rect) as opened:
            if not opened:
                return
            if is_loading and not has_tabs:
                widgets.skeleton_list_rows()
                return
            doc = workspace.active
            with theme.disabled(is_loading):
                if doc is not None and doc.kind is DocumentKind.MAP:
                    self.map_inspector_panel.draw_content()
                elif doc is not None and doc.kind is DocumentKind.ANIMATION:
                    self.animation_properties.draw()
                else:
                    self.asset_property.draw()
        if is_loading and has_tabs:
            label, detail, progress = self._loading_overlay_info()
            widgets.draw_panel_loading_overlay(
                "##right_loading_overlay",
                pos=(rect.x, rect.y),
                size=(rect.width, rect.height),
                label=label,
                detail=detail,
                progress=progress,
            )
