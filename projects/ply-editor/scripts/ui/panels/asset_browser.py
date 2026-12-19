"""Project asset browser panel registered via ``@register_panel('asset_browser')``."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.commands.create_node import CreateNodeCommand
from scripts.core.models.document import DocumentKind
from scripts.core.models.file_tree_types import FileKind
from scripts.core.models.scene_components import Sprite, Transform2D, encode_component
from scripts.core.node_ref import NodeRef
from scripts.ui import widgets
from scripts.ui.framework import icons
from scripts.ui.framework.registry import register_panel
from scripts.ui.framework.text_utils import set_tooltip
from scripts.ui.panels.base import DockPanel

if TYPE_CHECKING:
    import plyunit
    from scripts.core.engine_port import ServiceLocator
    from scripts.services.asset_service import AssetService
    from scripts.services.file_tree_service import FileTree
    from scripts.services.history_service import HistoryService
    from scripts.services.project_service import ProjectService
    from scripts.services.selection_service import SelectionService

__all__ = ("AssetBrowserPanel",)

_FILTERS: tuple[tuple[str, str], ...] = (
    ("all", "All"),
    ("image", "Images"),
    ("animation", "Animations"),
    ("map", "Maps"),
)


@register_panel("asset_browser")
class AssetBrowserPanel(DockPanel):
    """Searchable browser for images, spritesheets, animations, and maps."""

    title: ClassVar[str] = "Asset Browser"

    def __init__(self, services: ServiceLocator) -> None:
        super().__init__(services)
        self._project: ProjectService | None = None
        self._bus: plyunit.EventBus | None = None
        self._assets: AssetService | None = None
        self._file_tree: FileTree | None = None
        self._history: HistoryService | None = None
        self._selection: SelectionService | None = None
        self._search: str = ""
        self._filter: str = "all"

    def bind(
        self,
        *,
        project: ProjectService,
        bus: plyunit.EventBus,
        assets: AssetService | None = None,
        file_tree: FileTree | None = None,
        history: HistoryService | None = None,
        selection: SelectionService | None = None,
    ) -> None:
        self._project = project
        self._bus = bus
        self._assets = assets
        self._file_tree = file_tree
        self._history = history
        self._selection = selection

    def sync_file_tree(self, file_tree: FileTree) -> None:
        self._file_tree = file_tree

    def draw_content(self) -> None:
        changed, text = widgets.search_input(
            "##asset_browser_search", self._search, hint="Search assets..."
        )
        if changed:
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
                if widgets.button(label, small=True):
                    self._filter = key
            finally:
                if selected:
                    imgui.pop_style_color()

        imgui.separator()

        is_map = (
            self._project is not None
            and self._project.workspace.active is not None
            and self._project.workspace.active.kind is DocumentKind.MAP
        )

        with widgets.bordered_child("##asset_browser_list"):
            if self._file_tree is None or self._file_tree.is_empty:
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

            for entry in matches:
                imgui.push_id(entry.relative)
                try:
                    icon = icons.icon_for_file_kind(entry.kind)
                    label = icons.with_icon(icon, entry.name)
                    show_add_sprite = (
                        is_map
                        and entry.kind in (FileKind.IMAGE, FileKind.SIDECAR)
                        and entry.asset_id is not None
                        and self._history is not None
                    )
                    row_w = (
                        max(1.0, imgui.get_content_region_avail().x - 28.0)
                        if show_add_sprite
                        else 0.0
                    )
                    clicked, _ = imgui.selectable(
                        label, False, 0, imgui.ImVec2(row_w, 0.0)
                    )
                    set_tooltip(entry.relative)
                    if clicked:
                        self._open_entry(entry.kind, entry.asset_id, entry.path)

                    if show_add_sprite and entry.asset_id is not None:
                        imgui.same_line()
                        if widgets.icon_button(
                            icons.ADD,
                            id_suffix="add_sprite",
                            tooltip="Add as Sprite Node to active Map",
                            transparent=True,
                        ):
                            self._add_sprite_node(entry.asset_id, entry.path.stem)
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
        if self._bus is None:
            return
        if kind is FileKind.MAP:
            self._bus.publish(events.MAP_OPEN_REQUESTED, path)
        elif kind is FileKind.ANIMATION:
            self._bus.publish(events.ANIMATION_OPEN_REQUESTED, path)
        elif kind in (FileKind.IMAGE, FileKind.SIDECAR) and asset_id is not None:
            self._bus.publish(events.ASSET_OPEN_REQUESTED, asset_id)

    def _add_sprite_node(self, asset_id: str, name: str) -> None:
        if self._history is None:
            return
        width = 32.0
        height = 32.0
        if self._assets is not None:
            try:
                tex = self._assets.get_asset(asset_id)
                _sx, _sy, sw, sh = tex.source_rect
                if sw > 0 and sh > 0:
                    width = float(sw)
                    height = float(sh)
            except KeyError:
                pass
        cmd = CreateNodeCommand(
            kind="sprite",
            name=name,
            initial_components=[
                encode_component(Transform2D()),
                encode_component(Sprite(asset_id=asset_id, width=width, height=height)),
            ],
            label=f"Add Sprite {name}",
        )
        self._history.execute(cmd)
        if self._selection is not None and cmd.created_uid is not None:
            self._selection.set([NodeRef(cmd.created_uid)])
