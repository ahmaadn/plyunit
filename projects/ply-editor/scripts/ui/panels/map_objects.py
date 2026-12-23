"""Map objects list panel for managing ``doc.objects``."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.commands.map_commands import (
    AddObjectCommand,
    DeleteObjectsCommand,
    PasteObjectsCommand,
)
from scripts.core.models.map_document import MapDocument, MapObjectModel
from scripts.ui import widgets
from scripts.ui.framework import icons
from scripts.ui.framework.registry import register_panel
from scripts.ui.panels.base import DockPanel

if TYPE_CHECKING:
    import plyunit
    from scripts.core.engine_port import ServiceLocator
    from scripts.editor_nodes.editor_camera import CameraCanvas2D
    from scripts.services.history_service import HistoryService
    from scripts.services.project_service import ProjectService

__all__ = ("MapObjectsPanel",)


@register_panel("map_objects")
class MapObjectsPanel(DockPanel):
    """Searchable list of ``doc.objects`` with add, duplicate, delete, and pan."""

    title: ClassVar[str] = "Objects"

    def __init__(self, services: ServiceLocator) -> None:
        super().__init__(services)
        self._project: ProjectService | None = None
        self._history: HistoryService | None = None
        self._bus: plyunit.EventBus | None = None
        self._camera: CameraCanvas2D | None = None
        self._search: str = ""

    def bind(
        self,
        *,
        project: ProjectService,
        history: HistoryService,
        bus: plyunit.EventBus,
        camera: CameraCanvas2D | None = None,
    ) -> None:
        self._project = project
        self._history = history
        self._bus = bus
        self._camera = camera

    def draw_content(self) -> None:
        if self._project is None:
            return
        doc = self._project.workspace.active
        if not isinstance(doc, MapDocument):
            imgui.text_disabled("Open a map to manage objects.")
            return

        if (
            widgets.icon_button(
                icons.ADD, id_suffix="add_obj", tooltip="Add object at camera center"
            )
            and self._history is not None
        ):
            cx, cy = (
                (float(self._camera.pos[0]), float(self._camera.pos[1]))
                if self._camera is not None
                else (0.0, 0.0)
            )
            self._history.execute(
                AddObjectCommand(
                    doc=doc,
                    obj=MapObjectModel(type="object", world_x=cx, world_y=cy),
                )
            )
            self._notify_object_context(doc)
        imgui.same_line()
        if (
            widgets.icon_button(
                icons.DUPLICATE,
                id_suffix="dup_obj",
                tooltip="Duplicate selected objects",
            )
            and doc.selected_object_indices
            and self._history is not None
        ):
            tw, th = doc.settings.tile_size
            clones = []
            for idx in sorted(set(doc.selected_object_indices)):
                if 0 <= idx < len(doc.objects):
                    c = doc.objects[idx].clone()
                    c.world_x += float(tw)
                    c.world_y += float(th)
                    clones.append(c)
            if clones:
                self._history.execute(
                    PasteObjectsCommand(
                        doc=doc, objects=clones, label="Duplicate Objects"
                    )
                )
                self._notify_object_context(doc)
        imgui.same_line()
        if (
            widgets.icon_button(
                icons.DELETE, id_suffix="del_obj", tooltip="Delete selected objects"
            )
            and doc.selected_object_indices
            and self._history is not None
        ):
            self._history.execute(
                DeleteObjectsCommand(doc=doc, indices=list(doc.selected_object_indices))
            )

        changed, text = widgets.search_input(
            "##map_objects_search", self._search, hint="Search objects..."
        )
        if changed:
            self._search = text

        imgui.separator()

        needle = self._search.strip().lower()
        selected_set = set(doc.selected_object_indices)

        with widgets.bordered_child("##map_objects_list"):
            if not doc.objects:
                imgui.text_disabled("No objects on map.")
                return
            for idx, obj in enumerate(doc.objects):
                if needle and needle not in obj.type.lower():
                    continue
                is_sel = idx in selected_set
                label = (
                    f"{icons.with_icon(icons.CUBE, obj.type)}"
                    f"  ({obj.world_x:.0f}, {obj.world_y:.0f})##obj_{idx}"
                )
                clicked, _ = imgui.selectable(label, is_sel)
                if clicked:
                    doc.selected_object_indices = [idx]
                    self._notify_object_context(doc)
                if (
                    imgui.is_item_hovered()
                    and imgui.is_mouse_double_clicked(imgui.MouseButton_.left)
                    and self._bus is not None
                ):
                    self._bus.publish(
                        events.MAP_FOCUS_WORLD_POS, obj.world_x, obj.world_y
                    )

    def _notify_object_context(self, doc: MapDocument) -> None:
        doc.inspector_context = "object"
        if self._bus is not None:
            self._bus.publish(events.MAP_SELECTION_CHANGED, "object")
