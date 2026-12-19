from __future__ import annotations

import sys
from pathlib import Path

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.models.scene_components import Transform2D  # noqa: E402
from scripts.core.node_ref import NodeRef  # noqa: E402
from scripts.services.clipboard_service import ClipboardService  # noqa: E402
from scripts.services.history_service import HistoryService  # noqa: E402
from scripts.services.scene_gateway import SceneGateway  # noqa: E402


def test_clipboard_copy_paste_and_duplicate_with_undo() -> None:
    gw = SceneGateway()
    history = HistoryService(gw)
    clipboard = ClipboardService()

    root_uid = gw.create_node("sprite", None, name="Player")
    child_uid = gw.create_node("label", root_uid, name="HUD")

    assert clipboard.copy([NodeRef(root_uid), NodeRef(child_uid)], gw)
    assert clipboard.has_content

    pasted = clipboard.paste(gw, history, parent=None)
    assert len(pasted) == 1
    assert pasted[0].uid != root_uid

    pasted_root = gw.find_editor(pasted[0].uid)
    assert pasted_root is not None
    assert pasted_root.name == "Player Copy"
    pt = pasted_root.get_component(Transform2D)
    assert pt is not None
    assert (pt.x, pt.y) == (16.0, 16.0)
    assert len(gw.children(pasted_root.uid)) == 1

    # Undo removes entire pasted subtree in one step
    history.undo()
    assert len(gw.roots()) == 1

    duped = clipboard.duplicate([NodeRef(root_uid)], gw, history)
    assert len(duped) == 1
    assert len(gw.roots()) == 2
    history.undo()
    assert len(gw.roots()) == 1


def test_paste_subtree_command_bare_scene_applies_offset() -> None:
    from typing import TypeVar

    from scripts.core.engine_port import NodePort
    from scripts.core.models.scene_components import encode_component
    from scripts.core.node_ref import NodeUid
    from scripts.services.clipboard_service import PasteSubtreeCommand

    _T = TypeVar("_T")

    class _BareNode:
        def __init__(self, uid: NodeUid) -> None:
            self.uid = uid
            self.name = "Bare"
            self.kind = "node"
            self.parent_uid: NodeUid | None = None
            self._tf = Transform2D(x=10.0, y=20.0)

        def components(self) -> tuple[object, ...]:
            return (self._tf,)

        def get_component(self, kind: type[_T]) -> _T | None:
            return self._tf if isinstance(self._tf, kind) else None

        def children_uids(self) -> tuple[NodeUid, ...]:
            return ()

        def attach_component(self, component: object) -> None:
            if isinstance(component, Transform2D):
                self._tf = component

        def detach_component(self, component: object) -> None:
            _ = component

        def rename(self, name: str) -> None:
            self.name = name

    class _BareScene:
        def __init__(self) -> None:
            self._next = 1
            self._nodes: dict[NodeUid, _BareNode] = {}

        def find(self, uid: NodeUid) -> NodePort | None:
            return self._nodes.get(uid)

        def create(self, kind: str, parent: NodeUid | None, index: int | None = None):
            uid = NodeUid(self._next)
            self._next += 1
            self._nodes[uid] = _BareNode(uid)
            return uid

        def remove(self, uid: NodeUid) -> None:
            self._nodes.pop(uid, None)

        def reparent(self, uid: NodeUid, parent: NodeUid | None, index: int | None = None) -> None:
            pass

    scene = _BareScene()
    cmd = PasteSubtreeCommand(
        nodes=[
            {
                "uid": 1,
                "kind": "node",
                "parent_uid": None,
                "components": [encode_component(Transform2D(x=10.0, y=20.0))],
            }
        ],
        offset_xy=(5.0, -3.0),
    )
    cmd.execute(scene)
    created = scene.find(cmd.created_uids[0])
    assert created is not None
    tf = created.get_component(Transform2D)
    assert tf is not None
    assert (tf.x, tf.y) == (15.0, 17.0)
