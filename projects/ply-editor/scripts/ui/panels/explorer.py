from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from imgui_bundle import imgui

import plyunit
from scripts.app import events
from scripts.app.context import Context
from scripts.services.file_tree import FileKind
from scripts.ui import icons, widgets
from scripts.ui.panel import Panel
from scripts.ui.text_utils import set_tooltip

if TYPE_CHECKING:
    from scripts.services.file_tree import DirEntry, FileEntry, FileTree

__all__ = ("ExplorerPanel",)


logger = logging.getLogger(__name__)


class ExplorerPanel(Panel):
    """The project file tree.

    Attributes:
        relevant_only: Hide files the editor does not know. Defaults
            to False so the whole project shows, VS Code-style; noise
            is already controlled by the scan excludes. Restored from
            the per-project editor config on project open.
        search: File-name filter.
        selected: Relative path of the selected file.
        active_path: Absolute path of the open document, highlighted.
    """

    def __init__(self, ctx: Context, bus: plyunit.EventBus) -> None:
        """Create the panel."""
        super().__init__(ctx, bus)

        self._synced_root: Path | None = None
        self.relevant_only: bool = False
        self.search: str = ""
        self.selected: str | None = None
        self.active_path: Path | None = None

    def sync_project(self, file_tree: FileTree):
        """Wire the file-tree service to this panel after a scan completes.

        Args:
            file_tree: The file tree produced by a project scan.
        """
        self._file_tree = file_tree
        self._sync_persisted_state()

    def draw(self) -> None:
        """Draw the whole panel."""
        self._sync_persisted_state()
        self._draw_toolbar()
        imgui.separator()

        with widgets.bordered_child("##explorer_tree"):
            scanning = self.ctx.workspace.scanning
            if scanning:
                imgui.text_disabled("Scanning Project...")
                return

            tree = self._file_tree
            if tree.is_empty:
                if not scanning:
                    imgui.text_disabled("(Empty Project)")
            elif self.search.strip():
                self._draw_search_results(tree)
            else:
                self._draw_dir_children(tree.root)

            self._draw_background_context_menu()

    def _sync_persisted_state(self) -> None:
        """Pull per-project persisted settings when the project changes.

        Runs once per opened project (not per frame): when the project
        root changes, the explorer toggle is restored from the
        project's ``editor.json``.
        """
        if not self.ctx.project_active:
            return
        root = self.ctx.project_root
        if root == self._synced_root:
            return
        self._synced_root = root
        self.relevant_only = self.ctx.editor.explorer_relevant_only

    def _draw_toolbar(self) -> None:
        """Draw the search field, refresh button, and file filter."""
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
        if tree.root_path != Path():
            shown = tree.root.total_files(relevant_only=self.relevant_only)
            imgui.text_disabled(f"{shown} files - {tree.root_path.name}")

    def _visible(self, entry: FileEntry) -> bool:
        """Return whether a file passes the relevance filter.

        Args:
            entry: A file entry from the file tree.

        Returns:
            True when the file should be shown given the current
            ``relevant_only`` toggle.
        """
        return not self.relevant_only or entry.kind.is_relevant

    def _draw_search_results(self, tree: FileTree) -> None:
        """Draw search results as a flat list (no hierarchy).

        While searching, the folder structure gets in the way: the user
        is looking for one specific file, not its location.

        Args:
            tree: The file tree to search within.
        """
        matches = tree.search(self.search, relevant_only=self.relevant_only)
        if not matches:
            imgui.text_disabled("No matching files.")
            return
        for entry in matches:
            self._draw_file(entry, label=entry.relative)

    def _draw_dir_children(self, node: DirEntry) -> None:
        """Draw the folders, then the files, directly inside a node.

        Args:
            node: The directory node whose children are drawn.
        """
        for child in node.children.values():
            self._draw_dir(child)
        for entry in node.files:
            if self._visible(entry):
                self._draw_file(entry)

    def _draw_dir(self, node: DirEntry) -> None:
        """Draw one folder node, hiding fully filtered-out folders.

        Args:
            node: The directory node to draw.
        """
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
            self._draw_dir_children(node)
            imgui.tree_pop()

    def _draw_file_row(
        self, entry: FileEntry, text: str, *, selected: bool, enabled: bool
    ) -> bool:
        """Draw one file row with its label aligned to folder labels.

        The row background/hit area comes from a selectable (or a dummy
        for read-only files); the label is drawn manually at the same X
        where a tree node would place its label, so files and folders
        line up.

        Args:
            entry: The file entry being drawn.
            text: The label text to draw.
            selected: Whether this row is currently selected.
            enabled: Whether the row is clickable.

        Returns:
            True when the row was clicked.
        """
        style = imgui.get_style()
        # Same height as a tree node row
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
        """Draw one file row as a read-only row or a selectable.

        Args:
            entry: The file entry to draw.
            label: Override label text; defaults to ``entry.name``.
        """

        icon = (
            icons.icon_for_file_kind(entry.kind)
            if entry.kind != FileKind.OTHER
            else icons.icon_for_extension(entry.suffix.removeprefix("."))
        )
        text = icons.with_icon(icon, label or entry.name)

        if not entry.is_openable:
            # Read-only: shown for a complete structure, but not interactive.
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
        """Open a file according to its kind.

        Args:
            entry: The file entry to open.
        """
        if entry.kind is FileKind.MAP:
            # self.bus.publish(MAP_OPEN_REQUESTED, entry.path)
            return
        if entry.kind is FileKind.ANIMATION:
            self.bus.publish(events.ANIMATION_OPEN_REQUESTED, entry.path)
            return
        # Images and sidecars lead to the same asset document.

        if (
            entry.kind in (FileKind.IMAGE, FileKind.SIDECAR)
            and entry.asset_id is not None
        ):
            self.bus.publish(events.ASSET_OPEN_REQUESTED, entry.asset_id)

    def _draw_file_context_menu(self, entry: FileEntry) -> None:
        """Draw the right-click menu for a file row.

        Args:
            entry: The file entry the menu belongs to.
        """
        with widgets.context_menu(
            f"##filectx_{entry.relative}", header=entry.relative
        ) as opened:
            if not opened:
                return
            if entry.is_openable and widgets.menu_item("Open", icon_slot=False):
                self.selected = entry.relative
                self._activate(entry)
            if widgets.menu_item("Reveal in File Explorer", icon_slot=False):
                # self.bus.publish(FILE_REVEAL_REQUESTED, entry.path.parent)
                ...
            if widgets.menu_item("New Map in Here...", icon_slot=False):
                # self.bus.publish(MAP_NEW_REQUESTED, entry.path.parent)
                ...
            if widgets.menu_item("New Animation in Here...", icon_slot=False):
                self.bus.publish(events.APP_NEW_ANIMATION, entry.path.parent)
            if entry.kind is FileKind.MAP:
                imgui.separator()
                if widgets.menu_item("Delete Map", icon_slot=False):
                    # self.bus.publish(MAP_DELETE_REQUESTED, entry.path)
                    ...

    def _draw_dir_context_menu(self, node: DirEntry) -> None:
        """Draw the right-click menu for a folder node.

        Args:
            node: The directory node the menu belongs to.
        """
        with widgets.context_menu(
            f"##dirctx_{node.relative}", header=node.relative or "(root)"
        ) as opened:
            if not opened:
                return
            # self.bus.publish(MAP_NEW_REQUESTED, root / node.relative)
            if widgets.menu_item("New Map in Here...", icon_slot=False):
                ...
            if widgets.menu_item("New Animation in Here...", icon_slot=False):
                root = self._file_tree.root_path
                target_dir = root / node.relative if node.relative else root
                self.bus.publish(events.APP_NEW_ANIMATION, target_dir)
            # self.bus.publish(FILE_REVEAL_REQUESTED, root / node.relative)
            if widgets.menu_item("Reveal in File Explorer", icon_slot=False):
                ...

    def _draw_background_context_menu(self) -> None:
        """Draw the right-click menu for the empty area of the panel."""
        header = self._file_tree.root_path.name or "(root project)"
        with widgets.context_menu(
            "##explorer_bg_ctx", header=header, window=True
        ) as opened:
            if not opened:
                return
            if widgets.menu_item("New Map...", icon_slot=False):
                # self.bus.publish(MAP_NEW_REQUESTED, root)
                ...
            if widgets.menu_item("New Animation...", icon_slot=False):
                self.bus.publish(events.APP_NEW_ANIMATION, self._file_tree.root_path)
            if widgets.menu_item("Refresh", shortcut="F5", icon_slot=False):
                # self.bus.publish(APP_REFRESH_ASSETS)
                ...
