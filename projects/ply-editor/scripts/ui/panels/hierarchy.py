"""Scene-tree hierarchy panel registered via ``@register_panel('hierarchy')``."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, ClassVar

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.commands.create_node import CreateNodeCommand
from scripts.core.commands.delete_node import DeleteNodeCommand
from scripts.core.commands.reparent_node import ReparentNodeCommand
from scripts.core.commands.set_property import RenameNodeCommand
from scripts.core.models.document import DocumentKind
from scripts.core.node_ref import NodeRef, NodeUid
from scripts.ui import widgets
from scripts.ui.framework import icons, imgui_ctx
from scripts.ui.framework.registry import register_panel
from scripts.ui.panels.base import DockPanel

if TYPE_CHECKING:
    import plyunit
    from scripts.core.engine_port import EditorNodePort, ServiceLocator
    from scripts.services.clipboard_service import ClipboardService
    from scripts.services.history_service import HistoryService
    from scripts.services.project_service import ProjectService
    from scripts.services.scene_gateway import SceneGateway
    from scripts.services.selection_service import SelectionService

__all__ = ("HierarchyPanel",)

_DND_NODE_PAYLOAD = "PLY_EDITOR_NODE_UID"


@register_panel("hierarchy")
class HierarchyPanel(DockPanel):
    """Scene node tree with add/delete/rename, context menus, and reparent drag-drop."""

    title: ClassVar[str] = "Hierarchy"

    def __init__(self, services: ServiceLocator) -> None:
        super().__init__(services)
        self._project: ProjectService | None = None
        self._bus: plyunit.EventBus | None = None
        self._gateway: SceneGateway | None = None
        self._selection: SelectionService | None = None
        self._history: HistoryService | None = None
        self._clipboard: ClipboardService | None = None
        self._rename = widgets.InlineRename("hierarchy_rename")

    def bind(
        self,
        *,
        project: ProjectService,
        bus: plyunit.EventBus,
        gateway: SceneGateway,
        selection: SelectionService,
        history: HistoryService,
        clipboard: ClipboardService | None = None,
    ) -> None:
        self._project = project
        self._bus = bus
        self._gateway = gateway
        self._selection = selection
        self._history = history
        self._clipboard = clipboard

    def _is_map_active(self) -> bool:
        if self._project is None:
            return False
        doc = self._project.workspace.active
        return doc is not None and doc.kind is DocumentKind.MAP

    def draw_content(self) -> None:
        if not self._is_map_active():
            widgets.vspace(8.0)
            widgets.disabled_text(
                "Open or create a Map to edit the scene hierarchy.",
                wrapped=True,
            )
            return
        if self._gateway is None or self._history is None or self._selection is None:
            widgets.disabled_text("Scene gateway is not bound.", wrapped=True)
            return

        self._draw_toolbar()
        imgui.separator()

        with widgets.bordered_child("##hierarchy_tree"):
            roots = self._gateway.roots()
            if not roots:
                widgets.disabled_text("No nodes yet. Click + to add one.", wrapped=True)
            else:
                for node in roots:
                    self._draw_node(node)

            # Drop onto empty tree area to move node to root level.
            avail = imgui.get_content_region_avail()
            imgui.dummy(imgui.ImVec2(max(1.0, avail.x), max(24.0, avail.y)))
            self._handle_drop_target(new_parent=None)
            self._draw_background_context_menu()

    def _draw_toolbar(self) -> None:
        if widgets.icon_button(
            icons.ADD,
            text="Add",
            id_suffix="hier_add",
            tooltip="Add node to scene",
            transparent=False,
        ):
            imgui.open_popup("##hier_add_popup")

        with imgui_ctx.popup("##hier_add_popup") as opened:
            if opened:
                self._draw_add_node_items(parent=self._selected_parent_ref())

        imgui.same_line()
        has_sel = self._selection is not None and self._selection.primary() is not None
        if (
            widgets.icon_button(
                icons.DELETE,
                id_suffix="hier_del",
                tooltip="Delete selected node (Del)",
                transparent=True,
            )
            and has_sel
        ):
            self._delete_selected()

    def _selected_parent_ref(self) -> NodeRef | None:
        if self._selection is None:
            return None
        primary = self._selection.primary()
        return NodeRef(primary.uid) if primary is not None else None

    def _create_node(self, kind: str, parent: NodeRef | None) -> None:
        assert self._history is not None and self._selection is not None
        cmd = CreateNodeCommand(
            kind=kind,
            parent=parent,
            label=f"Create {kind.title()}",
        )
        self._history.execute(cmd)
        if cmd.created_uid is not None:
            self._selection.set([NodeRef(cmd.created_uid)])

    def _delete_node(self, node: EditorNodePort) -> None:
        assert self._history is not None and self._selection is not None
        assert self._gateway is not None
        parent_ref = NodeRef(node.parent_uid) if node.parent_uid is not None else None
        idx = self._gateway.sibling_index(node.uid)
        self._history.execute(
            DeleteNodeCommand(
                ref=NodeRef(node.uid),
                kind=node.kind,
                parent=parent_ref,
                index=idx,
                label=f"Delete {node.name}",
            )
        )
        self._selection.prune()

    def _delete_selected(self) -> None:
        assert self._selection is not None and self._gateway is not None
        primary = self._selection.primary()
        if primary is None:
            return
        editor_node = self._gateway.find_editor(primary.uid)
        if editor_node is not None:
            self._delete_node(editor_node)

    def _draw_add_node_items(self, parent: NodeRef | None) -> None:
        if widgets.menu_item("Empty Node", icon=icons.CROSSHAIR):
            self._create_node("node", parent)
        if widgets.menu_item("Sprite", icon=icons.IMAGE):
            self._create_node("sprite", parent)
        if widgets.menu_item("Label", icon=icons.FONT):
            self._create_node("label", parent)

    def _draw_node(self, node: EditorNodePort) -> None:
        assert self._gateway is not None and self._selection is not None
        assert self._history is not None
        uid_int = int(node.uid)
        children = self._gateway.children(node.uid)
        selected = self._selection.contains(NodeRef(node.uid))

        imgui.push_id(uid_int)
        try:
            if self._rename.is_editing(uid_int):
                committed = self._rename.draw_input()
                deactivated = imgui.is_item_deactivated()
                ok, new_name = self._rename.resolve(
                    committed=committed,
                    cancelled=deactivated and not committed,
                )
                if ok and new_name and new_name != node.name:
                    self._history.execute(
                        RenameNodeCommand(
                            ref=NodeRef(node.uid),
                            old_name=node.name,
                            new_name=new_name,
                        )
                    )
                return

            flags = int(
                imgui.TreeNodeFlags_.open_on_arrow
                | imgui.TreeNodeFlags_.span_avail_width
                | imgui.TreeNodeFlags_.frame_padding
                | imgui.TreeNodeFlags_.default_open
            )
            if not children:
                flags |= int(imgui.TreeNodeFlags_.leaf)
            if selected:
                flags |= int(imgui.TreeNodeFlags_.selected)

            node_icon = (
                icons.IMAGE
                if node.kind == "sprite"
                else (icons.FONT if node.kind == "label" else icons.CROSSHAIR)
            )
            label = f"{icons.with_icon(node_icon, node.name)}###node_{uid_int}"
            opened = imgui.tree_node_ex(label, flags)

            if imgui.is_item_clicked(0) and not imgui.is_item_toggled_open():
                self._selection.set([NodeRef(node.uid)])
            if imgui.is_item_hovered() and imgui.is_mouse_double_clicked(0):
                self._rename.start(uid_int, node.name)

            # Drag-and-drop source
            if imgui.begin_drag_drop_source():
                try:
                    imgui.set_drag_drop_payload_py_id(_DND_NODE_PAYLOAD, uid_int)
                    imgui.text(node.name)
                finally:
                    imgui.end_drag_drop_source()

            # Drag-and-drop target (reparent under this node)
            self._handle_drop_target(new_parent=NodeRef(node.uid))
            self._draw_node_context_menu(node)

            if opened:
                try:
                    for child in children:
                        self._draw_node(child)
                finally:
                    imgui.tree_pop()
        finally:
            imgui.pop_id()

    def _handle_drop_target(self, *, new_parent: NodeRef | None) -> None:
        if self._gateway is None or self._history is None:
            return
        if not imgui.begin_drag_drop_target():
            return
        try:
            payload = imgui.accept_drag_drop_payload_py_id(_DND_NODE_PAYLOAD)
            if payload is not None:
                source_uid = NodeUid(payload.data_id)
                source_node = self._gateway.find_editor(source_uid)
                if source_node is None:
                    return
                new_parent_uid = new_parent.uid if new_parent is not None else None
                if (
                    new_parent_uid == source_uid
                    or source_node.parent_uid == new_parent_uid
                ):
                    return
                old_parent_ref = (
                    NodeRef(source_node.parent_uid)
                    if source_node.parent_uid is not None
                    else None
                )
                old_idx = self._gateway.sibling_index(source_uid)
                with contextlib.suppress(ValueError):
                    self._history.execute(
                        ReparentNodeCommand(
                            ref=NodeRef(source_uid),
                            old_parent=old_parent_ref,
                            new_parent=new_parent,
                            old_index=old_idx,
                        )
                    )
        finally:
            imgui.end_drag_drop_target()

    def _draw_node_context_menu(self, node: EditorNodePort) -> None:
        assert self._selection is not None and self._gateway is not None
        assert self._history is not None
        with widgets.context_menu(f"##nodectx_{int(node.uid)}") as opened:
            if not opened:
                return
            with widgets.menu("Add Child") as add_open:
                if add_open:
                    self._draw_add_node_items(parent=NodeRef(node.uid))
            if widgets.menu_item("Rename", icon=icons.EDIT):
                self._rename.start(int(node.uid), node.name)
            imgui.separator()
            can_clip = self._clipboard is not None
            if widgets.menu_item("Duplicate", icon=icons.DUPLICATE, enabled=can_clip):
                self._selection.set([NodeRef(node.uid)])
                if self._bus is not None:
                    self._bus.publish(events.EDIT_DUPLICATE)
            if widgets.menu_item("Copy", icon=icons.COPY, enabled=can_clip):
                self._selection.set([NodeRef(node.uid)])
                if self._bus is not None:
                    self._bus.publish(events.EDIT_COPY)
            can_paste = self._clipboard is not None and self._clipboard.has_content
            if widgets.menu_item("Paste as Child", icon=icons.PASTE, enabled=can_paste):
                assert self._clipboard is not None
                pasted = self._clipboard.paste(
                    self._gateway, self._history, parent=NodeRef(node.uid)
                )
                if pasted:
                    self._selection.set(pasted)
            imgui.separator()
            if widgets.menu_item("Delete", icon=icons.DELETE):
                self._delete_node(node)

    def _draw_background_context_menu(self) -> None:
        with widgets.context_menu("##hier_bg_ctx", window=True) as opened:
            if not opened:
                return
            self._draw_add_node_items(parent=None)
            can_paste = (
                self._clipboard is not None
                and self._clipboard.has_content
                and self._gateway is not None
                and self._history is not None
                and self._selection is not None
            )
            if can_paste:
                imgui.separator()
                if widgets.menu_item("Paste", icon=icons.PASTE):
                    assert (
                        self._clipboard is not None
                        and self._gateway is not None
                        and self._history is not None
                        and self._selection is not None
                    )
                    pasted = self._clipboard.paste(
                        self._gateway, self._history, parent=None
                    )
                    if pasted:
                        self._selection.set(pasted)
