"""Adapter implementing ``EditorSceneAccess`` over real ``plyunit.NodeUnit`` trees."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, TypeVar

import plyunit
from scripts.core.engine_port import EditorNodePort, NodePort
from scripts.core.models.scene_components import (
    Label,
    Sprite,
    Transform2D,
    decode_component,
    encode_component,
)
from scripts.core.node_ref import NodeUid

__all__ = ("NodeUnitPort", "SceneGateway")

T = TypeVar("T")


def _default_name_for_kind(kind: str, uid: NodeUid) -> str:
    base = kind.strip().title() if kind.strip() else "Node"
    return f"{base}_{int(uid)}"


def _default_components_for_kind(kind: str) -> list[object]:
    normalized = kind.strip().lower()
    comps: list[object] = [Transform2D()]
    if normalized == "sprite":
        comps.append(Sprite())
    elif normalized == "label":
        comps.append(Label())
    return comps


class NodeUnitPort:
    """Wraps a real ``plyunit.NodeUnit`` and holds its editable scene components."""

    def __init__(
        self,
        uid: NodeUid,
        unit: plyunit.NodeUnit,
        kind: str,
        *,
        parent_uid: NodeUid | None = None,
        components: list[object] | None = None,
    ) -> None:
        self.uid: NodeUid = uid
        self.unit: plyunit.NodeUnit = unit
        self.kind: str = kind
        self.parent_uid: NodeUid | None = parent_uid
        self._children: list[NodeUid] = []
        self._components: list[object] = (
            list(components)
            if components is not None
            else _default_components_for_kind(kind)
        )
        if not any(isinstance(c, Transform2D) for c in self._components):
            self._components.insert(0, Transform2D())
        self.sync_transform()

    @property
    def name(self) -> str:
        return self.unit.name

    @name.setter
    def name(self, value: str) -> None:
        self.unit.name = value

    def rename(self, name: str) -> None:
        self.unit.name = name

    def children_uids(self) -> tuple[NodeUid, ...]:
        return tuple(self._children)

    def components(self) -> Iterable[object]:
        return tuple(self._components)

    def get_component(self, kind: type[T]) -> T | None:
        for comp in self._components:
            if isinstance(comp, kind):
                return comp
        return None

    def attach_component(self, component: object) -> None:
        existing = self.get_component(type(component))
        if existing is not None:
            self._components.remove(existing)
        self._components.append(component)
        if isinstance(component, Transform2D):
            self.sync_transform()

    def detach_component(self, component: object) -> None:
        if isinstance(component, Transform2D):
            return
        for idx, existing in enumerate(self._components):
            if existing is component or type(existing) is type(component):
                self._components.pop(idx)
                return

    def sync_transform(self) -> None:
        """Mirror the editor ``Transform2D`` component into ``plyunit.NodeUnit``."""
        transform = self.get_component(Transform2D)
        if transform is None:
            return
        self.unit.transform.set_position(float(transform.x), float(transform.y))
        self.unit.transform.set_rotation(float(transform.rotation))
        self.unit.transform.set_scale(
            float(transform.scale_x), float(transform.scale_y)
        )
        self.unit.visible = transform.visible


class SceneGateway(plyunit.ServiceUnit):
    """Bidirectional editor gateway over real ``plyunit.NodeUnit`` instances.

    ``plyunit.NodeUnit`` does not carry a persistent ``uid``; this service
    maintains ``_uid_to_port`` and ``_node_id_to_uid`` tables on the editor side
    without modifying ``packages/plyunit``.
    """

    def __init__(self, scene_manager: plyunit.SceneManager | None = None) -> None:
        super().__init__("SceneGateway", tags={"service", "scene_gateway"})
        self._scene_manager: plyunit.SceneManager | None = scene_manager
        self._root_unit: plyunit.NodeUnit = plyunit.NodeUnit(
            name="EditorSceneRoot", tags={"editor_scene_root"}
        )
        self._uid_to_port: dict[NodeUid, NodeUnitPort] = {}
        self._external_nodes: dict[NodeUid, NodePort] = {}
        self._node_id_to_uid: dict[int, NodeUid] = {}
        self._roots: list[NodeUid] = []
        self._next_uid: int = 1

    def bind_scene_manager(self, scene_manager: plyunit.SceneManager) -> None:
        """Bind the engine ``SceneManager`` explicitly."""
        self._scene_manager = scene_manager

    @property
    def current_scene(self) -> object | None:
        """Return the active engine scene via the ``current`` property."""
        if self._scene_manager is None:
            return None
        return self._scene_manager.current

    @property
    def root_unit(self) -> plyunit.NodeUnit:
        """Return the isolated editor root ``plyunit.NodeUnit``."""
        return self._root_unit

    def uid_for_unit(self, unit: plyunit.NodeUnit) -> NodeUid | None:
        """Look up the editor ``NodeUid`` backing a ``plyunit.NodeUnit``."""
        return self._node_id_to_uid.get(id(unit))

    def unit_for_uid(self, uid: NodeUid) -> plyunit.NodeUnit | None:
        """Look up the underlying ``plyunit.NodeUnit`` for ``uid``."""
        port = self._uid_to_port.get(uid)
        return port.unit if port is not None else None

    def register_node(self, node: NodePort) -> None:
        """Register an external node port by its ``NodeUid``."""
        if isinstance(node, NodeUnitPort):
            self._uid_to_port[node.uid] = node
            self._node_id_to_uid[id(node.unit)] = node.uid
            if node.uid not in self._roots and node.parent_uid is None:
                self._roots.append(node.uid)
        else:
            self._external_nodes[node.uid] = node
        if int(node.uid) >= self._next_uid:
            self._next_uid = int(node.uid) + 1

    def find(self, uid: NodeUid) -> NodePort | None:
        port = self._uid_to_port.get(uid)
        if port is not None:
            return port
        return self._external_nodes.get(uid)

    def find_editor(self, uid: NodeUid) -> EditorNodePort | None:
        return self._uid_to_port.get(uid)

    def _allocate_uid(self, requested: NodeUid | None = None) -> NodeUid:
        if requested is not None and requested not in self._uid_to_port:
            if int(requested) >= self._next_uid:
                self._next_uid = int(requested) + 1
            return requested
        uid = NodeUid(self._next_uid)
        self._next_uid += 1
        return uid

    def create(
        self,
        kind: str,
        parent: NodeUid | None,
        index: int | None = None,
    ) -> NodeUid:
        return self.create_node(kind, parent, index)

    def create_node(
        self,
        kind: str,
        parent: NodeUid | None,
        index: int | None = None,
        *,
        name: str | None = None,
        components: list[object] | None = None,
        uid: NodeUid | None = None,
    ) -> NodeUid:
        """Create a real ``plyunit.NodeUnit`` wrapped in ``NodeUnitPort``."""
        if parent is not None and parent not in self._uid_to_port:
            raise KeyError(f"Parent node uid={parent} not found")

        node_uid = self._allocate_uid(uid)
        node_name = (
            name.strip()
            if (name and name.strip())
            else _default_name_for_kind(kind, node_uid)
        )
        unit = plyunit.NodeUnit(name=node_name, tags={"editor_node", kind})
        port = NodeUnitPort(
            node_uid,
            unit,
            kind,
            parent_uid=parent,
            components=components,
        )
        self._uid_to_port[node_uid] = port
        self._node_id_to_uid[id(unit)] = node_uid

        if parent is None:
            self._root_unit.attach(unit)
            self._insert_into_list(self._roots, node_uid, index)
            self._reorder_unit_children(self._root_unit, self._roots)
        else:
            parent_port = self._uid_to_port[parent]
            parent_port.unit.attach(unit)
            self._insert_into_list(parent_port._children, node_uid, index)
            self._reorder_unit_children(parent_port.unit, parent_port._children)
        return node_uid

    def remove(self, uid: NodeUid) -> None:
        """Remove a node and its entire descendant subtree."""
        self._external_nodes.pop(uid, None)
        port = self._uid_to_port.get(uid)
        if port is None:
            return

        # Detach from parent or root list first
        if port.parent_uid is None:
            if uid in self._roots:
                self._roots.remove(uid)
            if port.unit in self._root_unit.children:
                self._root_unit.detach(port.unit)
        else:
            parent_port = self._uid_to_port.get(port.parent_uid)
            if parent_port is not None:
                if uid in parent_port._children:
                    parent_port._children.remove(uid)
                if port.unit in parent_port.unit.children:
                    parent_port.unit.detach(port.unit)

        # Clean up subtree entries recursively (post-order)
        stack: list[NodeUid] = [uid]
        to_delete: list[NodeUid] = []
        while stack:
            current = stack.pop()
            current_port = self._uid_to_port.get(current)
            if current_port is None:
                continue
            to_delete.append(current)
            stack.extend(current_port._children)

        for target_uid in reversed(to_delete):
            target_port = self._uid_to_port.pop(target_uid, None)
            if target_port is not None:
                self._node_id_to_uid.pop(id(target_port.unit), None)
                target_port._children.clear()

    def reparent(
        self, uid: NodeUid, parent: NodeUid | None, index: int | None = None
    ) -> None:
        """Move ``uid`` under ``parent`` (or root when ``None``) with cycle check."""
        port = self._uid_to_port.get(uid)
        if port is None:
            raise KeyError(f"Node uid={uid} not found")
        if parent is not None:
            if parent not in self._uid_to_port:
                raise KeyError(f"Parent node uid={parent} not found")
            if parent == uid or self._is_descendant(parent, uid):
                raise ValueError(
                    "Cannot reparent a node onto itself or its descendant."
                )

        old_parent_uid = port.parent_uid
        if old_parent_uid is None:
            if uid in self._roots:
                self._roots.remove(uid)
            old_parent_unit = self._root_unit
        else:
            old_parent_port = self._uid_to_port.get(old_parent_uid)
            old_parent_unit = (
                old_parent_port.unit if old_parent_port is not None else self._root_unit
            )
            if old_parent_port is not None and uid in old_parent_port._children:
                old_parent_port._children.remove(uid)

        if old_parent_uid != parent and port.unit in old_parent_unit.children:
            old_parent_unit.detach(port.unit)

        port.parent_uid = parent
        if parent is None:
            if port.unit.parent is not self._root_unit:
                self._root_unit.attach(port.unit)
            self._insert_into_list(self._roots, uid, index)
            self._reorder_unit_children(self._root_unit, self._roots)
        else:
            new_parent_port = self._uid_to_port[parent]
            if port.unit.parent is not new_parent_port.unit:
                new_parent_port.unit.attach(port.unit)
            self._insert_into_list(new_parent_port._children, uid, index)
            self._reorder_unit_children(new_parent_port.unit, new_parent_port._children)

    def roots(self) -> list[EditorNodePort]:
        return [
            self._uid_to_port[uid] for uid in self._roots if uid in self._uid_to_port
        ]

    def children(self, uid: NodeUid) -> list[EditorNodePort]:
        port = self._uid_to_port.get(uid)
        if port is None:
            return []
        return [
            self._uid_to_port[child_uid]
            for child_uid in port._children
            if child_uid in self._uid_to_port
        ]

    def iter_all(self) -> list[EditorNodePort]:
        out: list[EditorNodePort] = []

        def _visit(uid: NodeUid) -> None:
            port = self._uid_to_port.get(uid)
            if port is None:
                return
            out.append(port)
            for child_uid in port._children:
                _visit(child_uid)

        for root_uid in self._roots:
            _visit(root_uid)
        return out

    def sibling_index(self, uid: NodeUid) -> int:
        port = self._uid_to_port.get(uid)
        if port is None:
            return 0
        if port.parent_uid is None:
            siblings = self._roots
        else:
            parent_port = self._uid_to_port.get(port.parent_uid)
            if parent_port is None:
                return 0
            siblings = parent_port._children
        return siblings.index(uid) if uid in siblings else 0

    def _serialize_port(self, port: NodeUnitPort) -> dict[str, Any]:
        components_out: list[dict[str, Any]] = []
        for comp in port.components():
            try:
                components_out.append(encode_component(comp))
            except TypeError:
                continue
        return {
            "uid": int(port.uid),
            "name": port.name,
            "kind": port.kind,
            "parent_uid": int(port.parent_uid) if port.parent_uid is not None else None,
            "index": self.sibling_index(port.uid),
            "components": components_out,
        }

    def export_nodes(self) -> list[dict[str, Any]]:
        """Export the full scene tree in preorder as JSON-safe dictionaries."""
        return [
            self._serialize_port(port)
            for port in self.iter_all()
            if isinstance(port, NodeUnitPort)
        ]

    def export_subtree(self, uid: NodeUid) -> list[dict[str, Any]]:
        """Export ``uid`` and all descendants in preorder."""
        out: list[dict[str, Any]] = []

        def _visit(current_uid: NodeUid) -> None:
            port = self._uid_to_port.get(current_uid)
            if port is None:
                return
            out.append(self._serialize_port(port))
            for child_uid in port._children:
                _visit(child_uid)

        _visit(uid)
        return out

    def restore_subtree(
        self,
        nodes: list[dict[str, Any]],
        *,
        parent_override: NodeUid | None = None,
        use_parent_override: bool = False,
        remap_uids: bool = False,
        name_suffix: str = "",
        offset_xy: tuple[float, float] = (0.0, 0.0),
    ) -> list[NodeUid]:
        """Restore serialized node dicts into the scene, returning created UIDs."""
        if not nodes:
            return []
        created: list[NodeUid] = []
        uid_map: dict[int, NodeUid] = {}

        for idx, raw in enumerate(nodes):
            raw_uid = raw.get("uid")
            raw_uid_int = (
                raw_uid
                if isinstance(raw_uid, int) and not isinstance(raw_uid, bool)
                else None
            )
            raw_parent = raw.get("parent_uid")
            raw_parent_int = (
                raw_parent
                if isinstance(raw_parent, int) and not isinstance(raw_parent, bool)
                else None
            )
            kind = str(raw.get("kind") or "node")
            raw_name = raw.get("name")
            name = raw_name if isinstance(raw_name, str) and raw_name else None
            if idx == 0 and name_suffix and name:
                name = f"{name}{name_suffix}"

            decoded_components: list[object] = []
            raw_comps = raw.get("components")
            if isinstance(raw_comps, list):
                for comp_dict in raw_comps:
                    if isinstance(comp_dict, dict):
                        comp = decode_component(comp_dict)
                        if comp is not None:
                            if (
                                idx == 0
                                and isinstance(comp, Transform2D)
                                and (offset_xy[0] != 0.0 or offset_xy[1] != 0.0)
                            ):
                                comp.x += offset_xy[0]
                                comp.y += offset_xy[1]
                            decoded_components.append(comp)

            if idx == 0 and use_parent_override:
                parent_uid = parent_override
            elif raw_parent_int is not None and raw_parent_int in uid_map:
                parent_uid = uid_map[raw_parent_int]
            elif (
                not remap_uids
                and raw_parent_int is not None
                and NodeUid(raw_parent_int) in self._uid_to_port
            ):
                parent_uid = NodeUid(raw_parent_int)
            else:
                parent_uid = None

            raw_index = raw.get("index")
            raw_index_int = (
                raw_index
                if isinstance(raw_index, int) and not isinstance(raw_index, bool)
                else None
            )
            target_index = (
                raw_index_int
                if raw_index_int is not None
                and not remap_uids
                and not use_parent_override
                else None
            )
            requested_uid = (
                NodeUid(raw_uid_int)
                if (raw_uid_int is not None and not remap_uids)
                else None
            )
            new_uid = self.create_node(
                kind,
                parent_uid,
                target_index,
                name=name,
                components=decoded_components or None,
                uid=requested_uid,
            )
            if raw_uid_int is not None:
                uid_map[raw_uid_int] = new_uid
            created.append(new_uid)
        return created

    def load_nodes(self, nodes: list[dict[str, Any]]) -> None:
        """Replace the entire scene contents with serialized ``nodes``."""
        self.clear()
        self.restore_subtree(nodes)

    def clear(self) -> None:
        """Remove all nodes from the editor scene."""
        for child in list(self._root_unit.children):
            self._root_unit.detach(child)
        self._uid_to_port.clear()
        self._external_nodes.clear()
        self._node_id_to_uid.clear()
        self._roots.clear()
        self._next_uid = 1

    def _is_descendant(self, candidate: NodeUid, ancestor: NodeUid) -> bool:
        current: NodeUid | None = candidate
        visited: set[NodeUid] = set()
        while current is not None and current not in visited:
            if current == ancestor:
                return True
            visited.add(current)
            port = self._uid_to_port.get(current)
            if port is None:
                return False
            current = port.parent_uid
        return False

    @staticmethod
    def _insert_into_list(
        items: list[NodeUid], uid: NodeUid, index: int | None
    ) -> None:
        if index is None:
            items.append(uid)
            return
        clamped = max(0, min(index, len(items)))
        items.insert(clamped, uid)

    def _reorder_unit_children(
        self, parent_unit: plyunit.NodeUnit, ordered_uids: list[NodeUid]
    ) -> None:
        ordered_units: list[plyunit.NodeUnit] = []
        for uid in ordered_uids:
            port = self._uid_to_port.get(uid)
            if port is not None:
                ordered_units.append(port.unit)
        parent_unit.children = ordered_units
