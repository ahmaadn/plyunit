"""Editor clipboard service supporting subtree copy, paste, and duplicate."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import plyunit
from scripts.core.command import Command, CompositeCommand
from scripts.core.models.scene_components import Transform2D, decode_component
from scripts.core.node_ref import NodeRef, NodeUid
from scripts.core.serialization.scene_codec import (
    decode_node_subtree,
    encode_node_subtree,
)

if TYPE_CHECKING:
    from scripts.core.engine_port import SceneAccess
    from scripts.services.history_service import HistoryService

__all__ = ("ClipboardService", "PasteSubtreeCommand")


@dataclass
class PasteSubtreeCommand(Command):
    """Create a subtree copy with fresh UIDs and remove it on undo."""

    nodes: list[dict[str, Any]]
    parent: NodeRef | None = None
    name_suffix: str = ""
    offset_xy: tuple[float, float] = (16.0, 16.0)
    label: str = "Paste Node"
    created_uids: list[NodeUid] = field(default_factory=list, init=False)

    def execute(self, scene: SceneAccess) -> None:
        restore_subtree = getattr(scene, "restore_subtree", None)
        if callable(restore_subtree):
            parent_uid = self.parent.uid if self.parent is not None else None
            self.created_uids = list(
                restore_subtree(
                    self.nodes,
                    parent_override=parent_uid,
                    use_parent_override=True,
                    remap_uids=True,
                    name_suffix=self.name_suffix,
                    offset_xy=self.offset_xy,
                )
            )
            return

        # Minimal fallback for bare SceneAccess implementations.
        parent_uid = self.parent.uid if self.parent is not None else None
        self.created_uids = []
        uid_map: dict[int, NodeUid] = {}
        for idx, raw in enumerate(self.nodes):
            kind = str(raw.get("kind") or "node")
            raw_parent = raw.get("parent_uid")
            target_parent = (
                uid_map[raw_parent]
                if idx > 0 and isinstance(raw_parent, int) and raw_parent in uid_map
                else parent_uid
            )
            new_uid = scene.create(kind, target_parent)
            raw_uid = raw.get("uid")
            if isinstance(raw_uid, int):
                uid_map[raw_uid] = new_uid
            if idx == 0:
                node = scene.find(new_uid)
                if node is not None:
                    existing_tf = node.get_component(Transform2D)
                    if existing_tf is not None:
                        existing_tf.x += self.offset_xy[0]
                        existing_tf.y += self.offset_xy[1]
                        sync_transform = getattr(node, "sync_transform", None)
                        if callable(sync_transform):
                            sync_transform()
                    else:
                        raw_comps = raw.get("components")
                        attach = getattr(node, "attach_component", None)
                        if isinstance(raw_comps, list) and callable(attach):
                            for comp_dict in raw_comps:
                                if isinstance(comp_dict, dict):
                                    comp = decode_component(comp_dict)
                                    if isinstance(comp, Transform2D):
                                        comp.x += self.offset_xy[0]
                                        comp.y += self.offset_xy[1]
                                        attach(comp)
            self.created_uids.append(new_uid)

    def undo(self, scene: SceneAccess) -> None:
        if self.created_uids:
            scene.remove(self.created_uids[0])
            self.created_uids = []


class ClipboardService(plyunit.ServiceUnit):
    """Stores serialized editor payloads for copy/paste/duplicate operations."""

    def __init__(self) -> None:
        super().__init__("ClipboardService", tags={"service", "clipboard"})
        self._payload: dict[str, Any] | None = None

    @property
    def has_content(self) -> bool:
        return self._payload is not None

    def set_payload(self, payload: dict[str, Any]) -> None:
        self._payload = dict(payload)

    def get_payload(self) -> dict[str, Any] | None:
        return dict(self._payload) if self._payload is not None else None

    def clear(self) -> None:
        self._payload = None

    def _export_top_level_subtrees(
        self, refs: list[NodeRef], gateway: SceneAccess
    ) -> list[list[dict[str, Any]]]:
        export_subtree = getattr(gateway, "export_subtree", None)
        if not callable(export_subtree):
            return []

        selected_uids = {ref.uid for ref in refs}
        find_editor = getattr(gateway, "find_editor", None)

        subtrees: list[list[dict[str, Any]]] = []
        seen: set[NodeUid] = set()
        for ref in refs:
            if ref.uid in seen or gateway.find(ref.uid) is None:
                continue
            # Skip descendants whose ancestor is also in refs to avoid double copies.
            if callable(find_editor):
                node = find_editor(ref.uid)
                parent_uid = node.parent_uid if node is not None else None
                skip = False
                visited: set[NodeUid] = set()
                while parent_uid is not None and parent_uid not in visited:
                    if parent_uid in selected_uids:
                        skip = True
                        break
                    visited.add(parent_uid)
                    parent_node = find_editor(parent_uid)
                    parent_uid = (
                        parent_node.parent_uid if parent_node is not None else None
                    )
                if skip:
                    continue
            seen.add(ref.uid)
            exported = list(export_subtree(ref.uid))
            if exported:
                subtrees.append(exported)
        return subtrees

    def copy(self, refs: list[NodeRef], gateway: SceneAccess) -> bool:
        """Copy the selected node subtrees into the editor clipboard."""
        subtrees = self._export_top_level_subtrees(refs, gateway)
        if not subtrees:
            return False
        flattened: list[dict[str, Any]] = []
        for subtree in subtrees:
            flattened.extend(subtree)
        self._payload = encode_node_subtree(flattened)
        return True

    def paste(
        self,
        gateway: SceneAccess,
        history: HistoryService,
        parent: NodeRef | None = None,
    ) -> list[NodeRef]:
        """Paste clipboard subtrees under ``parent`` as a single undoable command."""
        _ = gateway
        if self._payload is None:
            return []
        nodes = decode_node_subtree(self._payload)
        if not nodes:
            return []
        groups = _split_subtrees(nodes)
        commands = [
            PasteSubtreeCommand(
                nodes=group,
                parent=parent,
                name_suffix=" Copy",
                offset_xy=(16.0, 16.0),
                label="Paste Node",
            )
            for group in groups
        ]
        composite = CompositeCommand("Paste", commands)
        history.execute(composite)
        return [NodeRef(cmd.created_uids[0]) for cmd in commands if cmd.created_uids]

    def duplicate(
        self,
        refs: list[NodeRef],
        gateway: SceneAccess,
        history: HistoryService,
    ) -> list[NodeRef]:
        """Duplicate selected subtrees next to their parents as one undo step."""
        subtrees = self._export_top_level_subtrees(refs, gateway)
        if not subtrees:
            return []
        commands: list[PasteSubtreeCommand] = []
        for group in subtrees:
            raw_parent = group[0].get("parent_uid")
            parent_ref = (
                NodeRef(NodeUid(raw_parent)) if isinstance(raw_parent, int) else None
            )
            commands.append(
                PasteSubtreeCommand(
                    nodes=group,
                    parent=parent_ref,
                    name_suffix=" Copy",
                    offset_xy=(16.0, 16.0),
                    label="Duplicate Node",
                )
            )
        composite = CompositeCommand("Duplicate", commands)
        history.execute(composite)
        return [NodeRef(cmd.created_uids[0]) for cmd in commands if cmd.created_uids]


def _split_subtrees(nodes: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Partition a flat preorder list of nodes into independent subtree groups."""
    known_uids = {raw["uid"] for raw in nodes if isinstance(raw.get("uid"), int)}
    groups: list[list[dict[str, Any]]] = []
    uid_to_group: dict[int, list[dict[str, Any]]] = {}
    for raw in nodes:
        raw_uid = raw.get("uid")
        raw_parent = raw.get("parent_uid")
        if (
            isinstance(raw_parent, int)
            and raw_parent in known_uids
            and raw_parent in uid_to_group
        ):
            target = uid_to_group[raw_parent]
        else:
            target = []
            groups.append(target)
        target.append(raw)
        if isinstance(raw_uid, int):
            uid_to_group[raw_uid] = target
    return groups
