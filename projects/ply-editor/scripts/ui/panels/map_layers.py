"""Tilemap layer management panel registered via ``@register_panel``."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.commands.map_commands import (
    AddLayerCommand,
    DeleteLayerCommand,
    RenameLayerCommand,
    UpdateLayerMetaCommand,
)
from scripts.core.models.map_document import LayerMetaModel, MapDocument
from scripts.ui import widgets
from scripts.ui.framework import icons
from scripts.ui.framework.registry import register_panel
from scripts.ui.panels.base import DockPanel

if TYPE_CHECKING:
    import plyunit
    from scripts.core.engine_port import ServiceLocator
    from scripts.services.history_service import HistoryService
    from scripts.services.project_service import ProjectService

__all__ = ("MapLayersPanel",)


@register_panel("map_layers")
class MapLayersPanel(DockPanel):
    """Manage tilemap layers in draw order with quick toggles and inline rename."""

    title: ClassVar[str] = "Layers"

    def __init__(self, services: ServiceLocator) -> None:
        super().__init__(services)
        self._project: ProjectService | None = None
        self._history: HistoryService | None = None
        self._bus: plyunit.EventBus | None = None
        self._rename = widgets.InlineRename()

    def bind(
        self,
        *,
        project: ProjectService,
        history: HistoryService,
        bus: plyunit.EventBus,
    ) -> None:
        self._project = project
        self._history = history
        self._bus = bus

    def draw_content(self) -> None:
        if self._project is None:
            return
        doc = self._project.workspace.active
        if not isinstance(doc, MapDocument):
            imgui.text_disabled("Open a map to edit layers.")
            return

        if widgets.icon_button(
            icons.ADD, id_suffix="add_layer", tooltip="Add new layer"
        ):
            self._add_layer(doc)
        imgui.same_line()
        active_id = doc.ensure_active_layer()
        if (
            widgets.icon_button(
                icons.DUPLICATE, id_suffix="dup_layer", tooltip="Duplicate active layer"
            )
            and active_id in doc.layers
        ):
            self._duplicate_layer(doc, active_id)
        imgui.same_line()
        can_delete = active_id in doc.layers and len(doc.layers) > 1
        imgui.begin_disabled(not can_delete)
        try:
            if (
                widgets.icon_button(
                    icons.DELETE,
                    id_suffix="del_layer",
                    tooltip="Delete active layer"
                    if can_delete
                    else "Cannot delete the last remaining layer",
                )
                and can_delete
                and self._history is not None
            ):
                self._history.execute(DeleteLayerCommand(doc=doc, layer_id=active_id))
        finally:
            imgui.end_disabled()

        imgui.separator()

        with widgets.bordered_child("##map_layers_list"):
            for layer_id in doc.sorted_layer_ids():
                meta = doc.layers[layer_id]
                self._draw_layer_row(doc, layer_id, meta)

    def _add_layer(self, doc: MapDocument) -> None:
        if self._history is None:
            return
        new_id = doc.next_layer_id()
        meta = LayerMetaModel(name=f"Layer {new_id}")
        self._history.execute(
            AddLayerCommand(doc=doc, layer_id=new_id, meta=meta, label="Add Layer")
        )
        self._notify_layer_context(doc)

    def _duplicate_layer(self, doc: MapDocument, src_id: str) -> None:
        if self._history is None:
            return
        src = doc.layers[src_id]
        new_id = doc.next_layer_id()
        meta = src.clone()
        meta.name = f"{src.name} Copy"
        self._history.execute(
            AddLayerCommand(
                doc=doc,
                layer_id=new_id,
                meta=meta,
                label="Duplicate Layer",
                copy_from_layer_id=src_id,
            )
        )
        self._notify_layer_context(doc)

    def _notify_layer_context(self, doc: MapDocument) -> None:
        doc.inspector_context = "layer"
        if self._bus is not None:
            self._bus.publish(events.MAP_SELECTION_CHANGED, "layer")

    def _draw_layer_row(
        self, doc: MapDocument, layer_id: str, meta: LayerMetaModel
    ) -> None:
        is_active = doc.active_layer_id == layer_id
        imgui.push_id(f"layer_{layer_id}")

        # Visible toggle
        if (
            widgets.toggle_icon_button(
                meta.visible,
                icon_active=icons.EYE,
                icon_inactive=icons.EYE_SLASH,
                id_suffix=f"vis_{layer_id}",
                tooltip_active="Visible (click to hide)",
                tooltip_inactive="Hidden (click to show)",
                transparent=not meta.visible,
            )
            and self._history is not None
        ):
            updated = meta.clone()
            updated.visible = not meta.visible
            self._history.execute(
                UpdateLayerMetaCommand(
                    doc=doc,
                    layer_id=layer_id,
                    old_meta=meta.clone(),
                    new_meta=updated,
                    label="Toggle Layer Visibility",
                )
            )
        imgui.same_line()

        # Physics toggle
        if (
            widgets.toggle_icon_button(
                meta.physics_enabled,
                icon_active=icons.SHIELD,
                icon_inactive=icons.SHIELD,
                id_suffix=f"phys_{layer_id}",
                tooltip_active="Physics enabled",
                tooltip_inactive="Physics disabled",
                transparent=not meta.physics_enabled,
            )
            and self._history is not None
        ):
            updated = meta.clone()
            updated.physics_enabled = not meta.physics_enabled
            self._history.execute(
                UpdateLayerMetaCommand(
                    doc=doc,
                    layer_id=layer_id,
                    old_meta=meta.clone(),
                    new_meta=updated,
                    label="Toggle Layer Physics",
                )
            )
        imgui.same_line()

        # Y-sort toggle
        if (
            widgets.toggle_icon_button(
                meta.y_sort_enabled,
                icon_active=icons.SORT,
                icon_inactive=icons.SORT,
                id_suffix=f"ys_{layer_id}",
                tooltip_active="Y-sort enabled (overrides baked)",
                tooltip_inactive="Y-sort disabled",
                transparent=not meta.y_sort_enabled,
            )
            and self._history is not None
        ):
            updated = meta.clone()
            updated.y_sort_enabled = not meta.y_sort_enabled
            self._history.execute(
                UpdateLayerMetaCommand(
                    doc=doc,
                    layer_id=layer_id,
                    old_meta=meta.clone(),
                    new_meta=updated,
                    label="Toggle Layer Y-Sort",
                )
            )
        imgui.same_line()

        rename_key = f"layer_{id(doc)}_{layer_id}"
        if self._rename.is_editing(rename_key):
            committed = self._rename.draw_input(
                width=imgui.get_content_region_avail().x
            )
            done, new_name = self._rename.resolve(committed=committed)
            if (
                done
                and new_name
                and self._history is not None
                and new_name != meta.name
            ):
                self._history.execute(
                    RenameLayerCommand(
                        doc=doc,
                        layer_id=layer_id,
                        old_name=meta.name,
                        new_name=new_name,
                    )
                )
        else:
            label = f"[{layer_id}] {meta.name}"
            clicked, _ = imgui.selectable(f"{label}##sel", is_active)
            if clicked:
                doc.active_layer_id = layer_id
                self._notify_layer_context(doc)
            if imgui.is_item_hovered() and imgui.is_mouse_double_clicked(
                imgui.MouseButton_.left
            ):
                self._rename.start(rename_key, meta.name)

            with widgets.context_menu(f"##lctx_{layer_id}", header=label) as opened:
                if opened:
                    if widgets.menu_item("Rename", icon_slot=False):
                        self._rename.start(rename_key, meta.name)
                    if widgets.menu_item("Duplicate", icon_slot=False):
                        self._duplicate_layer(doc, layer_id)
                    if (
                        len(doc.layers) > 1
                        and widgets.menu_item("Delete", icon_slot=False)
                        and self._history is not None
                    ):
                        self._history.execute(
                            DeleteLayerCommand(doc=doc, layer_id=layer_id)
                        )

        imgui.pop_id()
