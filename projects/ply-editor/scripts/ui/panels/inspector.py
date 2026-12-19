"""Schema-driven component inspector panel registered via ``@register_panel``."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from imgui_bundle import imgui

from scripts.core.commands.add_component import (
    AddComponentCommand,
    RemoveComponentCommand,
)
from scripts.core.commands.create_node import CreateNodeCommand
from scripts.core.commands.set_property import RenameNodeCommand
from scripts.core.models.scene_components import (
    ADDABLE_COMPONENT_NAMES,
    COMPONENT_TYPES,
    Transform2D,
)
from scripts.core.node_ref import NodeRef
from scripts.core.schema import iter_editable
from scripts.ui import widgets
from scripts.ui.framework import icons, imgui_ctx
from scripts.ui.framework.registry import register_panel
from scripts.ui.inspectors.components import component_drawer_for, draw_component_fields
from scripts.ui.inspectors.field_row import draw_field_row
from scripts.ui.panels.base import DockPanel

if TYPE_CHECKING:
    from scripts.core.engine_port import EditorNodePort, ServiceLocator
    from scripts.services.asset_service import AssetService
    from scripts.services.history_service import HistoryService
    from scripts.services.scene_gateway import SceneGateway
    from scripts.services.selection_service import SelectionService

__all__ = ("InspectorPanel",)


@register_panel("inspector")
class InspectorPanel(DockPanel):
    """Inspects and edits the primary selected scene node and its components."""

    title: ClassVar[str] = "Inspector"

    def __init__(self, services: ServiceLocator) -> None:
        super().__init__(services)
        self._gateway: SceneGateway | None = None
        self._selection: SelectionService | None = None
        self._history: HistoryService | None = None
        self._assets: AssetService | None = None

    def bind(
        self,
        *,
        gateway: SceneGateway,
        selection: SelectionService,
        history: HistoryService,
        assets: AssetService | None = None,
    ) -> None:
        self._gateway = gateway
        self._selection = selection
        self._history = history
        self._assets = assets

    def draw_content(self) -> None:
        if self._gateway is None or self._selection is None or self._history is None:
            widgets.disabled_text("Inspector is not bound.", wrapped=True)
            return

        primary = self._selection.primary()
        if primary is None:
            widgets.disabled_text(
                "Select a node in Hierarchy or Viewport.", wrapped=True
            )
            widgets.vspace(6.0)
            if widgets.button("Add Empty Node"):
                cmd = CreateNodeCommand(kind="node", label="Create Node")
                self._history.execute(cmd)
                if cmd.created_uid is not None:
                    self._selection.set([NodeRef(cmd.created_uid)])
            imgui.same_line()
            if widgets.button("Add Sprite"):
                cmd = CreateNodeCommand(kind="sprite", label="Create Sprite")
                self._history.execute(cmd)
                if cmd.created_uid is not None:
                    self._selection.set([NodeRef(cmd.created_uid)])
            return

        node = self._gateway.find_editor(primary.uid)
        if node is None:
            widgets.disabled_text("Selected node no longer exists.", wrapped=True)
            return

        ref = NodeRef(node.uid)
        self._draw_header(ref, node)
        imgui.separator()

        asset_ids = self._assets.list_texture_ids() if self._assets is not None else []
        for comp in list(node.components()):
            self._draw_component(ref, comp, asset_ids)

        imgui.separator()
        self._draw_add_component(ref, node)

    def _draw_header(self, ref: NodeRef, node: EditorNodePort) -> None:
        assert self._history is not None
        imgui.text_disabled(f"UID #{int(node.uid)}  |  {node.kind}")
        changed, new_name = imgui.input_text("Name", node.name)
        if imgui.is_item_activated():
            self._history.begin_gesture()
        if changed and new_name != node.name:
            self._history.execute(
                RenameNodeCommand(ref=ref, old_name=node.name, new_name=new_name)
            )
        if imgui.is_item_deactivated():
            self._history.end_gesture()

    def _draw_component(self, ref: NodeRef, comp: object, asset_ids: list[str]) -> None:
        assert self._history is not None
        comp_type = type(comp)
        comp_name = comp_type.__name__
        imgui.push_id(comp_name)
        try:
            header_x = imgui.get_cursor_pos_x()
            avail_w = imgui.get_content_region_avail().x
            header_flags = int(imgui.TreeNodeFlags_.default_open)
            if not isinstance(comp, Transform2D):
                header_flags |= int(imgui.TreeNodeFlags_.allow_overlap)
            opened = imgui.collapsing_header(comp_name, header_flags)
            if not isinstance(comp, Transform2D):
                btn_w = widgets.icon_button_width(icons.CLOSE)
                imgui.same_line(max(header_x + 24.0, header_x + avail_w - btn_w))
                if widgets.icon_button(
                    icons.CLOSE,
                    id_suffix=f"rm_{comp_name}",
                    tooltip=f"Remove {comp_name}",
                ):
                    self._history.execute(
                        RemoveComponentCommand(
                            ref=ref,
                            component=comp,
                            label=f"Remove {comp_name}",
                        )
                    )
                    return

            if opened:
                if asset_ids and any(
                    spec.meta.kind in ("asset", "texture")
                    for spec in iter_editable(comp_type)
                ):
                    draw_component_fields(ref, comp, self._history, asset_ids=asset_ids)
                else:
                    drawer = component_drawer_for(comp_type)
                    if drawer is not None:
                        drawer(ref, comp, self._history)
                    else:
                        for spec in iter_editable(comp_type):
                            draw_field_row(ref, comp, spec, self._history)
        finally:
            imgui.pop_id()

    def _draw_add_component(self, ref: NodeRef, node: EditorNodePort) -> None:
        assert self._history is not None
        available = [
            name
            for name in ADDABLE_COMPONENT_NAMES
            if name in COMPONENT_TYPES
            and node.get_component(COMPONENT_TYPES[name]) is None
        ]
        if not available:
            return
        if widgets.button("Add Component", size=imgui.ImVec2(-1.0, 0.0)):
            imgui.open_popup("##add_component_popup")
        with imgui_ctx.popup("##add_component_popup") as opened:
            if not opened:
                return
            for name in available:
                if widgets.menu_item(name, icon=icons.ADD):
                    comp = COMPONENT_TYPES[name]()
                    self._history.execute(
                        AddComponentCommand(
                            ref=ref,
                            component=comp,
                            label=f"Add {name}",
                        )
                    )
