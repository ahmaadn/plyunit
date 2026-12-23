"""Main editor screen hosting menus, sidebars, tabs, viewport, and bottom panels."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, cast

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.commands.animation_commands import DeleteFrameCommand
from scripts.core.models.animation_document import AnimationDocument
from scripts.core.models.document import DocumentKind
from scripts.core.models.map_document import MapDocument, MapTool
from scripts.core.models.tab_actions import TabAction, TabActionKind
from scripts.ui import widgets
from scripts.ui.framework import icons, imgui_ctx, theme
from scripts.ui.framework.layout import SPLITTER_THICKNESS, DockLayout, Rect
from scripts.ui.framework.registry import panel_types
from scripts.ui.menus.bar import MainMenuBar
from scripts.ui.panels.animation_properties import AnimationProperties
from scripts.ui.panels.animation_timeline import AnimationTimeline
from scripts.ui.panels.asset_browser import AssetBrowserPanel
from scripts.ui.panels.asset_properties import AssetProperties
from scripts.ui.panels.base import Panel
from scripts.ui.panels.console import ConsolePanel
from scripts.ui.panels.explorer import ExplorerPanel
from scripts.ui.panels.map_assets import MapAssetsPanel
from scripts.ui.panels.map_inspector import (
    MapInspectorPanel,
    draw_auto_clear_empty_chunks_toggle,
    draw_clear_empty_chunks_button,
)
from scripts.ui.panels.map_layers import MapLayersPanel
from scripts.ui.panels.map_objects import MapObjectsPanel
from scripts.ui.panels.status_bar import StatusBar
from scripts.ui.panels.tabs import TabBar
from scripts.ui.panels.tileset_palette import TilesetPalettePanel
from scripts.ui.panels.viewport import ViewportPanel

if TYPE_CHECKING:
    import plyunit
    from scripts.editor_nodes.editor_camera import CameraCanvas2D
    from scripts.services.asset_service import AssetService
    from scripts.services.clipboard_service import ClipboardService
    from scripts.services.editor_state_service import EditorStateService
    from scripts.services.file_tree_service import FileTree
    from scripts.services.history_service import HistoryService
    from scripts.services.job_service import JobService
    from scripts.services.log_service import LogService
    from scripts.services.play_service import PlayService
    from scripts.services.project_service import ProjectService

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


class _MinimalLocator:
    """Minimal ``ServiceLocator`` passed to registered ``DockPanel`` classes."""

    def __init__(self, mapping: dict[str, object]) -> None:
        self._mapping = mapping

    def one(self, target: str) -> object:
        if target not in self._mapping:
            raise KeyError(f"Service {target!r} not registered in EditorScreen")
        return self._mapping[target]

    def one_or_none(self, target: str) -> object | None:
        return self._mapping.get(target)

    def group(self, tag: str) -> list[object]:
        _ = tag
        return list(self._mapping.values())


class EditorScreen(Panel):
    """Composes the active editor chrome and registry-driven map editor panels."""

    def __init__(
        self,
        ctx: ProjectService,
        bus: plyunit.EventBus,
        *,
        assets: AssetService | None = None,
        history: HistoryService | None = None,
        clipboard: ClipboardService | None = None,
        play_service: PlayService | None = None,
        log_service: LogService | None = None,
        editor_state: EditorStateService | None = None,
        jobs: JobService | None = None,
        camera: CameraCanvas2D | None = None,
        file_tree: FileTree | None = None,
        on_delete_map_confirmed: object = None,
    ) -> None:
        super().__init__(ctx, bus)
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
            ctx, bus, assets=assets, history=history
        )
        self.animation_timeline = AnimationTimeline(
            ctx, bus, assets=assets, history=history
        )

        # Instantiate registered dock panels via panel_types() registry.
        locator_map: dict[str, object] = {"@ProjectService": ctx, "@EventBus": bus}
        if assets is not None:
            locator_map["@Assets"] = assets
        if history is not None:
            locator_map["@HistoryService"] = history
        if clipboard is not None:
            locator_map["@ClipboardService"] = clipboard
        if play_service is not None:
            locator_map["@PlayService"] = play_service
        if log_service is not None:
            locator_map["@LogService"] = log_service
        if editor_state is not None:
            locator_map["@EditorStateService"] = editor_state
        locator = _MinimalLocator(locator_map)
        registered = panel_types()

        self.map_layers_panel = cast(MapLayersPanel, registered["map_layers"](locator))
        self.tileset_palette_panel = cast(
            TilesetPalettePanel, registered["tileset_palette"](locator)
        )
        self.map_assets_panel = cast(MapAssetsPanel, registered["map_assets"](locator))
        self.map_objects_panel = cast(
            MapObjectsPanel, registered["map_objects"](locator)
        )
        self.map_inspector_panel = cast(
            MapInspectorPanel, registered["map_inspector"](locator)
        )
        self.asset_browser_panel = cast(
            AssetBrowserPanel, registered["asset_browser"](locator)
        )
        self.viewport_panel = cast(ViewportPanel, registered["viewport"](locator))
        self.console_panel = cast(ConsolePanel, registered["console"](locator))

        if history is not None:
            self.map_layers_panel.bind(project=ctx, history=history, bus=bus)
            self.map_objects_panel.bind(
                project=ctx, history=history, bus=bus, camera=camera
            )
            if assets is not None:
                self.map_inspector_panel.bind(
                    project=ctx,
                    history=history,
                    assets=assets,
                    clipboard=clipboard,
                    editor_state=editor_state,
                )
                if editor_state is not None:
                    self.tileset_palette_panel.bind(
                        project=ctx,
                        assets=assets,
                        history=history,
                        bus=bus,
                        editor_state=editor_state,
                    )
                    self.map_assets_panel.bind(
                        project=ctx,
                        assets=assets,
                        history=history,
                        bus=bus,
                        editor_state=editor_state,
                    )
        self.asset_browser_panel.bind(
            project=ctx,
            bus=bus,
            file_tree=file_tree,
        )
        self.viewport_panel.bind(
            project=ctx,
            bus=bus,
            editor_state=editor_state,
        )
        if log_service is not None:
            self.console_panel.bind(log_service=log_service)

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
        if (
            self.show_console
            and isinstance(self.ctx.workspace.active, MapDocument)
            and self.ctx.editor.map_assets_visible
        ):
            self._pending_bottom_tab = "Console"

    def _on_map_assets_panel_toggle(self) -> None:
        self.ctx.editor.map_assets_visible = not self.ctx.editor.map_assets_visible
        if self.ctx.editor.map_assets_visible and self.show_console:
            self._pending_bottom_tab = "Assets"
        if self.ctx.project_active:
            self.ctx.save_editor_config()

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

    def draw(self) -> None:
        self.menus.show_console = self.show_console
        self.menus.draw()
        has_tabs = not self.ctx.workspace.is_empty
        active_doc = self.ctx.workspace.active
        is_anim = active_doc is not None and active_doc.kind is DocumentKind.ANIMATION
        show_map_assets = (
            isinstance(active_doc, MapDocument) and self.ctx.editor.map_assets_visible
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
                        self.map_layers_panel.draw_content()
                with widgets.tab_item(
                    icons.CHECKERBOARD, tooltip="Tileset Palette"
                ) as opened:
                    if opened:
                        self.tileset_palette_panel.draw_content()
                with widgets.tab_item(icons.CUBE, tooltip="Objects") as opened:
                    if opened:
                        self.map_objects_panel.draw_content()
                with widgets.tab_item(icons.IMAGE, tooltip="Assets") as opened:
                    if opened:
                        self.asset_browser_panel.draw_content()
                with widgets.tab_item(icons.SETTINGS, tooltip="Settings") as opened:
                    if opened:
                        self._draw_settings_tab()

    def _draw_settings_tab(self) -> None:
        widgets.vspace(6.0)
        proj_name = self.ctx.project.name or "(No Project)"
        imgui.text_unformatted(f"Project: {proj_name}")
        imgui.separator()
        widgets.vspace(4.0)

        draw_auto_clear_empty_chunks_toggle(
            self.ctx,
            id_suffix="settings_auto_clear_empty_chunks",
        )

        widgets.vspace(6.0)
        doc = self.ctx.workspace.active
        if isinstance(doc, MapDocument):
            empty_count = doc.empty_chunk_count()
            widgets.disabled_text(f"Empty chunks in active map: {empty_count}")
            draw_clear_empty_chunks_button(
                doc,
                project=self.ctx,
                history=self._history,
                id_suffix="settings_clear_empty_chunks",
            )
        else:
            widgets.disabled_text("Open a map to clear empty chunks.", wrapped=True)

    def _draw_viewport_overlay(self) -> None:
        vp = self.layout.viewport
        if vp.width <= 0.0 or vp.height <= 0.0:
            return

        if self.ctx.workspace.is_empty:
            msg = "Select an image or map from the Explorer to begin."
            text_size = imgui.calc_text_size(msg)
            pos = imgui.ImVec2(
                vp.x + (vp.width - text_size.x) * 0.5,
                vp.y + (vp.height - text_size.y) * 0.5,
            )
            imgui.set_next_window_pos(pos)
            flags = int(
                imgui.WindowFlags_.no_decoration
                | imgui.WindowFlags_.no_background
                | imgui.WindowFlags_.no_move
                | imgui.WindowFlags_.no_inputs
                | imgui.WindowFlags_.always_auto_resize
                | imgui.WindowFlags_.no_saved_settings
            )
            with imgui_ctx.window("##viewport_empty_hint", None, flags) as (
                expanded,
                _,
            ):
                if expanded:
                    imgui.text_disabled(msg)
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
                    if imgui.is_item_hovered():
                        imgui.set_tooltip(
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
                imgui.same_line()
                imgui.text_disabled(icons.INFO)
                if imgui.is_item_hovered():
                    imgui.set_tooltip("Scroll: zoom\nMiddle mouse or Space + drag: pan")

    def _shortcuts_blocked(self) -> bool:
        io = imgui.get_io()
        return (
            io.want_text_input
            or imgui.is_any_item_active()
            or imgui.is_popup_open("", int(imgui.PopupFlags_.any_popup_id))
        )

    def _handle_history_shortcuts(self, active_doc: object) -> None:
        io = imgui.get_io()
        if not io.key_ctrl or self._shortcuts_blocked():
            return

        if imgui.is_key_pressed(imgui.Key.z, repeat=False):
            if io.key_shift:
                if self._history is not None:
                    self._history.redo()
                elif isinstance(active_doc, AnimationDocument):
                    active_doc.redo()
            elif self._history is not None:
                self._history.undo()
            elif isinstance(active_doc, AnimationDocument):
                active_doc.undo()
        elif imgui.is_key_pressed(imgui.Key.y, repeat=False):
            if self._history is not None:
                self._history.redo()
            elif isinstance(active_doc, AnimationDocument):
                active_doc.redo()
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
        elif self._editor_state is not None:
            for key, tool_id in _TOOL_KEYS:
                if imgui.is_key_pressed(key, repeat=False):
                    self._editor_state.active_tool = tool_id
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
        ):
            if self._history is not None and doc.active_clip_name is not None:
                self._history.execute(
                    DeleteFrameCommand(
                        doc, doc.active_clip_name, doc.selected_frame_index
                    )
                )
            else:
                doc.delete_frame(doc.selected_frame_index)

    def draw_right_sidebar(self, rect: Rect) -> None:
        with self.layout.fixed_window("##sidebar_right", rect) as opened:
            if not opened:
                return
            doc = self.ctx.workspace.active
            if doc is not None and doc.kind is DocumentKind.MAP:
                self.map_inspector_panel.draw_content()
            elif doc is not None and doc.kind is DocumentKind.ANIMATION:
                self.animation_properties.draw()
            else:
                self.asset_property.draw()
