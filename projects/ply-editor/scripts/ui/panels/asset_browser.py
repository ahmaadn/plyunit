"""Project asset browser panel."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.models.document import DocumentKind
from scripts.core.models.file_tree_types import FileKind
from scripts.core.models.workspace import ProjectLoadPhase
from scripts.ui import widgets
from scripts.ui.framework import icons, theme
from scripts.ui.framework.text_utils import set_tooltip
from scripts.ui.panels.base import DockPanel

if TYPE_CHECKING:
    import plyunit
    from scripts.services.project import ProjectService
    from scripts.utils.file_tree import FileTree

__all__ = ("AssetBrowserPanel",)

_FILTERS: tuple[tuple[str, str], ...] = (
    ("all", "All"),
    ("image", "Images"),
    ("animation", "Animations"),
    ("map", "Maps"),
)


class AssetBrowserPanel(DockPanel):
    """Searchable browser for images, spritesheets, animations, and maps."""

    title: ClassVar[str] = "Asset Browser"

    def __init__(
        self,
        *,
        project: ProjectService,
        bus: plyunit.EventBus,
        file_tree: FileTree,
    ) -> None:
        super().__init__()
        self._project: ProjectService = project
        self._bus: plyunit.EventBus = bus
        self._file_tree: FileTree = file_tree
        self._search: str = ""
        self._filter: str = "all"

    def sync_file_tree(self, file_tree: FileTree) -> None:
        self._file_tree = file_tree

    def draw_content(self) -> None:
        workspace = self._project.workspace
        phase = workspace.load_phase
        is_loading = workspace.is_loading or workspace.scanning
        is_scanning = phase is ProjectLoadPhase.SCANNING or (
            workspace.scanning and phase is ProjectLoadPhase.IDLE
        )
        is_loading_assets = phase is ProjectLoadPhase.LOADING_ASSETS

        with theme.disabled(is_loading or phase is ProjectLoadPhase.FAILED):
            changed, text = widgets.search_input(
                "##asset_browser_search", self._search, hint="Search assets..."
            )
            if changed and not is_loading:
                self._search = text

            for idx, (key, label) in enumerate(_FILTERS):
                if idx > 0:
                    imgui.same_line()
                selected = self._filter == key
                if selected:
                    imgui.push_style_color(
                        imgui.Col_.button,
                        imgui.get_style_color_vec4(imgui.Col_.button_active),
                    )
                try:
                    if widgets.button(label, small=True) and not is_loading:
                        self._filter = key
                finally:
                    if selected:
                        imgui.pop_style_color()

        imgui.separator()

        is_map = (
            workspace.active is not None and workspace.active.kind is DocumentKind.MAP
        )

        with widgets.bordered_child("##asset_browser_list"):
            if phase is ProjectLoadPhase.FAILED:
                widgets.error_text(
                    workspace.load_error or "Project scan failed; check log.",
                    wrapped=True,
                )
                return

            if is_scanning:
                widgets.skeleton_list_rows()
                return

            if self._file_tree.is_empty:
                widgets.disabled_text("No scanned assets yet.", wrapped=True)
                return

            matches = [
                entry
                for entry in self._file_tree.search(self._search, relevant_only=True)
                if self._matches_filter(entry.kind)
            ]
            if not matches:
                widgets.disabled_text("No matching assets.", wrapped=True)
                return

            if is_loading_assets:
                total = max(1, workspace.load_total)
                frac = workspace.load_done / total
                imgui.text_disabled(
                    f"Loading assets... {workspace.load_done}/{workspace.load_total}"
                )
                widgets.loading_progress_bar(
                    frac,
                    width=max(48.0, imgui.get_content_region_avail().x - 4.0),
                    height=3.0,
                )
                imgui.separator()
                with theme.disabled(True):
                    for entry in matches:
                        icon = icons.icon_for_file_kind(entry.kind)
                        label = icons.with_icon(icon, entry.name)
                        imgui.text_disabled(label)
                return

            for entry in matches:
                imgui.push_id(entry.relative)
                try:
                    icon = icons.icon_for_file_kind(entry.kind)
                    label = icons.with_icon(icon, entry.name)
                    show_add_tile = (
                        entry.kind in (FileKind.IMAGE, FileKind.SIDECAR)
                        and entry.asset_id is not None
                    )
                    row_w = (
                        max(1.0, imgui.get_content_region_avail().x - 28.0)
                        if show_add_tile
                        else 0.0
                    )
                    clicked, _ = imgui.selectable(
                        label, False, 0, imgui.ImVec2(row_w, 0.0)
                    )
                    set_tooltip(entry.relative)
                    if clicked:
                        self._open_entry(entry.kind, entry.asset_id, entry.path)

                    if show_add_tile and entry.asset_id is not None:
                        imgui.same_line()
                        with theme.disabled(not is_map):
                            if (
                                widgets.icon_button(
                                    icons.ADD,
                                    id_suffix="add_tile",
                                    tooltip=(
                                        "Add to Map Tileset"
                                        if is_map
                                        else "Open a map to add tiles"
                                    ),
                                    transparent=True,
                                )
                                and is_map
                            ):
                                self._bus.publish(
                                    events.MAP_ADD_TILES_REQUESTED, [entry.asset_id]
                                )
                finally:
                    imgui.pop_id()

    def _matches_filter(self, kind: FileKind) -> bool:
        if self._filter == "all":
            return True
        if self._filter == "image":
            return kind in (FileKind.IMAGE, FileKind.SIDECAR)
        if self._filter == "animation":
            return kind is FileKind.ANIMATION
        if self._filter == "map":
            return kind is FileKind.MAP
        return True

    def _open_entry(self, kind: FileKind, asset_id: str | None, path: object) -> None:
        if kind is FileKind.MAP:
            self._bus.publish(events.MAP_OPEN_REQUESTED, path)
        elif kind is FileKind.ANIMATION:
            self._bus.publish(events.ANIMATION_OPEN_REQUESTED, path)
        elif kind in (FileKind.IMAGE, FileKind.SIDECAR) and asset_id is not None:
            self._bus.publish(events.ASSET_OPEN_REQUESTED, asset_id)
