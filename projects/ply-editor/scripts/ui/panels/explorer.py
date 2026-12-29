"""VS Code-style project file explorer panel."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.models.file_tree_types import FileKind
from scripts.ui import widgets
from scripts.ui.framework import icons, theme
from scripts.ui.framework.text_utils import set_tooltip
from scripts.ui.panels.base import Panel

if TYPE_CHECKING:
    import plyunit
    from scripts.core.models.file_tree_types import DirEntry, FileEntry
    from scripts.services.project import ProjectService
    from scripts.utils.file_tree import FileTree

__all__ = ("ExplorerPanel",)

logger = logging.getLogger(__name__)


class ExplorerPanel(Panel):
    """The project file tree panel."""

    def __init__(self, ctx: ProjectService, bus: plyunit.EventBus) -> None:
        super().__init__(ctx, bus)
        self._file_tree: FileTree | None = None
        self._synced_root: Path | None = None
        self.relevant_only: bool = False
        self.search: str = ""
        self.selected: str | None = None
        self.active_path: Path | None = None

    def sync_project(self, file_tree: FileTree) -> None:
        self._file_tree = file_tree
        self._sync_persisted_state()

    def draw(self) -> None:
        self._sync_persisted_state()
        self._draw_toolbar()
        imgui.separator()

        with widgets.bordered_child("##explorer_tree"):
            scanning = self.ctx.workspace.scanning
            if scanning:
                imgui.text_disabled("Scanning Project...")
                return

            tree = self._file_tree
            if tree is None or tree.is_empty:
                imgui.text_disabled("(Empty Project)")
            elif self.search.strip():
                self._draw_search_results(tree)
            else:
                self._draw_dir_children(tree.root)

            self._draw_background_context_menu()

    def _sync_persisted_state(self) -> None:
        if not self.ctx.project_active:
            return
        root = self.ctx.project_root
        if root == self._synced_root:
            return
        self._synced_root = root
        self.relevant_only = self.ctx.editor.explorer_relevant_only

    def _draw_toolbar(self) -> None:
        style = imgui.get_style()
        refresh_w = widgets.icon_button_width(icons.REFRESH)
        input_w = max(
            1.0,
            imgui.get_content_region_avail().x - refresh_w - style.item_spacing.x,
        )
        changed, text = widgets.search_input(
            "##explorer_search", self.search, hint="Search files...", width=input_w
        )
        if changed:
            self.search = text

        imgui.same_line()
        if widgets.icon_button(
            icons.REFRESH, id_suffix="explorer", tooltip="Rescan folder (F5)"
        ):
            self.bus.publish(events.APP_REFRESH_ASSETS)

        changed, value = imgui.checkbox("Editor files only", self.relevant_only)
        if changed:
            self.relevant_only = value
            self.ctx.editor.explorer_relevant_only = value

        set_tooltip(
            "Show only images, maps, and config files.\n"
            "When enabled, other files are hidden."
        )

        tree = self._file_tree
        if tree is not None and tree.root_path != Path():
            shown = tree.root.total_files(relevant_only=self.relevant_only)
            imgui.text_disabled(f"{shown} files - {tree.root_path.name}")

    def _visible(self, entry: FileEntry) -> bool:
        return not self.relevant_only or entry.kind.is_relevant

    def _draw_search_results(self, tree: FileTree) -> None:
        matches = tree.search(self.search, relevant_only=self.relevant_only)
        if not matches:
            imgui.text_disabled("No matching files.")
            return
        for entry in matches:
            with theme.id_scope(entry.relative):
                self._draw_file(entry, label=entry.relative)

    def _draw_dir_children(self, node: DirEntry) -> None:
        for child in node.children.values():
            with theme.id_scope(f"d_{child.relative}"):
                self._draw_dir(child)
        for entry in node.files:
            if self._visible(entry):
                with theme.id_scope(f"f_{entry.relative}"):
                    self._draw_file(entry)

    def _draw_dir(self, node: DirEntry) -> None:
        if self.relevant_only and not node.has_relevant():
            return

        flags = int(
            imgui.TreeNodeFlags_.open_on_arrow
            | imgui.TreeNodeFlags_.open_on_double_click
            | imgui.TreeNodeFlags_.span_avail_width
            | imgui.TreeNodeFlags_.frame_padding
        )
        if not node.children and not any(self._visible(f) for f in node.files):
            flags |= int(imgui.TreeNodeFlags_.leaf)

        node_name = icons.with_icon(icons.folder_icon(is_open=node.is_open), node.name)
        opened = widgets.rounded_tree_node(f"{node_name}###dir_{node.relative}", flags)

        if opened != node.is_open:
            node.is_open = opened

        self._draw_dir_context_menu(node)
        if opened:
            try:
                self._draw_dir_children(node)
            finally:
                imgui.tree_pop()

    def _draw_file_row(
        self, entry: FileEntry, text: str, *, selected: bool, enabled: bool
    ) -> bool:
        style = imgui.get_style()
        height = imgui.get_text_line_height() + style.frame_padding.y * 1.5
        origin = imgui.get_cursor_screen_pos()

        draw_list = imgui.get_window_draw_list()
        clicked = False
        if enabled:
            clicked, _ = imgui.selectable(
                f"##file_{entry.relative}", selected, 0, imgui.ImVec2(0, height)
            )
        else:
            imgui.dummy(imgui.ImVec2(imgui.get_content_region_avail().x, height))

        color = imgui.get_color_u32(
            imgui.Col_.text if enabled else imgui.Col_.text_disabled
        )
        label_pos = imgui.ImVec2(
            origin.x + imgui.get_tree_node_to_label_spacing(),
            origin.y + style.frame_padding.y,
        )
        draw_list.add_text(label_pos, color, text)
        return clicked

    def _draw_file(self, entry: FileEntry, *, label: str | None = None) -> None:
        icon = (
            icons.icon_for_file_kind(entry.kind)
            if entry.kind is not FileKind.OTHER
            else icons.icon_for_extension(entry.suffix.removeprefix("."))
        )
        text = icons.with_icon(icon, label or entry.name)

        if not entry.is_openable:
            self._draw_file_row(entry, text, selected=False, enabled=False)
            set_tooltip(f"{entry.relative}\n(Cannot be opened in this editor)")
            self._draw_file_context_menu(entry)
            return

        is_active = self.active_path is not None and entry.path == self.active_path
        selected = self.selected == entry.relative or is_active

        clicked = self._draw_file_row(entry, text, selected=selected, enabled=True)
        set_tooltip(entry.relative)
        if clicked:
            self.selected = entry.relative
            self._activate(entry)
        self._draw_file_context_menu(entry)

    def _activate(self, entry: FileEntry) -> None:
        if entry.kind is FileKind.MAP:
            self.bus.publish(events.MAP_OPEN_REQUESTED, entry.path)
            return
        if entry.kind is FileKind.ANIMATION:
            self.bus.publish(events.ANIMATION_OPEN_REQUESTED, entry.path)
            return
        if (
            entry.kind in (FileKind.IMAGE, FileKind.SIDECAR)
            and entry.asset_id is not None
        ):
            self.bus.publish(events.ASSET_OPEN_REQUESTED, entry.asset_id)

    def _draw_file_context_menu(self, entry: FileEntry) -> None:
        with widgets.context_menu(
            f"##filectx_{entry.relative}", header=entry.relative
        ) as opened:
            if not opened:
                return
            if entry.is_openable and widgets.menu_item("Open", icon_slot=False):
                self.selected = entry.relative
                self._activate(entry)
            if widgets.menu_item("Reveal in File Explorer", icon_slot=False):
                self.bus.publish(events.EXPLORER_REVEAL_REQUESTED, entry.path)
            if widgets.menu_item("New Map in Here...", icon_slot=False):
                self.bus.publish(events.APP_NEW_MAP, entry.path.parent)
            if widgets.menu_item("New Animation in Here...", icon_slot=False):
                self.bus.publish(events.APP_NEW_ANIMATION, entry.path.parent)
            if entry.kind is FileKind.MAP:
                imgui.separator()
                if widgets.menu_item("Delete Map", icon_slot=False):
                    self.bus.publish(events.EXPLORER_DELETE_MAP_REQUESTED, entry.path)

    def _draw_dir_context_menu(self, node: DirEntry) -> None:
        with widgets.context_menu(
            f"##dirctx_{node.relative}", header=node.relative or "(root)"
        ) as opened:
            if not opened or self._file_tree is None:
                return
            root = self._file_tree.root_path
            target_dir = root / node.relative if node.relative else root
            if widgets.menu_item("New Map in Here...", icon_slot=False):
                self.bus.publish(events.APP_NEW_MAP, target_dir)
            if widgets.menu_item("New Animation in Here...", icon_slot=False):
                self.bus.publish(events.APP_NEW_ANIMATION, target_dir)
            if widgets.menu_item("Reveal in File Explorer", icon_slot=False):
                self.bus.publish(events.EXPLORER_REVEAL_REQUESTED, target_dir)

    def _draw_background_context_menu(self) -> None:
        if self._file_tree is None:
            return
        header = self._file_tree.root_path.name or "(root project)"
        with widgets.context_menu(
            "##explorer_bg_ctx", header=header, window=True
        ) as opened:
            if not opened:
                return
            if widgets.menu_item("New Map...", icon_slot=False):
                self.bus.publish(events.APP_NEW_MAP, self._file_tree.root_path)
            if widgets.menu_item("New Animation...", icon_slot=False):
                self.bus.publish(events.APP_NEW_ANIMATION, self._file_tree.root_path)
            if widgets.menu_item("Refresh", shortcut="F5", icon_slot=False):
                self.bus.publish(events.APP_REFRESH_ASSETS)
