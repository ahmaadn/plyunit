from __future__ import annotations

import sys
from pathlib import Path

import pytest

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.models.scene_components import Sprite, Transform2D  # noqa: E402
from scripts.services.scene_gateway import SceneGateway  # noqa: E402


def test_scene_gateway_wraps_node_unit_and_syncs_transform() -> None:
    gw = SceneGateway()
    uid = gw.create_node("sprite", None, name="Hero")
    unit = gw.unit_for_uid(uid)
    assert unit is not None
    assert unit.name == "Hero"
    assert gw.uid_for_unit(unit) == uid

    port = gw.find_editor(uid)
    assert port is not None
    transform = port.get_component(Transform2D)
    sprite = port.get_component(Sprite)
    assert transform is not None and sprite is not None

    transform.x = 128.0
    transform.y = 64.0
    transform.rotation = 30.0
    transform.scale_x = 2.0
    transform.scale_y = 1.5
    transform.visible = False
    port.sync_transform()

    assert unit.transform.local.position == (128.0, 64.0)
    assert unit.transform.local.rotation == 30.0
    assert unit.transform.local.scale == (2.0, 1.5)
    assert unit.visible is False


def test_scene_gateway_export_load_and_reparent() -> None:
    gw = SceneGateway()
    a = gw.create_node("node", None, name="A")
    b = gw.create_node("node", None, name="B")
    c = gw.create_node("label", a, name="C")

    gw.reparent(c, b, index=0)
    assert [n.name for n in gw.children(b)] == ["C"]
    assert gw.children(a) == []

    with pytest.raises(ValueError):
        gw.reparent(b, c)

    exported = gw.export_nodes()
    gw2 = SceneGateway()
    gw2.load_nodes(exported)
    assert [n.name for n in gw2.roots()] == ["A", "B"]
    assert [n.name for n in gw2.children(gw2.roots()[1].uid)] == ["C"]

    gw2.remove(gw2.roots()[1].uid)
    assert [n.name for n in gw2.roots()] == ["A"]


def test_restore_subtree_ignores_bool_ids_and_isolated_remap() -> None:
    gw = SceneGateway()
    existing = gw.create_node("node", None, name="Existing")
    # bool uid/parent_uid/index must not coerce to 1 or 0
    created = gw.restore_subtree([
        {"uid": True, "kind": "node", "name": "BoolNode", "parent_uid": False, "index": True}
    ])
    assert len(created) == 1
    assert created[0] != existing
    node = gw.find_editor(created[0])
    assert node is not None
    assert node.parent_uid is None

    # When remap_uids=True, an unmapped parent_uid must NOT attach to unrelated existing node
    remapped = gw.restore_subtree(
        [
            {"uid": 50, "kind": "node", "name": "RootPaste", "parent_uid": None},
            {"uid": 51, "kind": "node", "name": "OrphanParent", "parent_uid": int(existing)},
        ],
        remap_uids=True,
    )
    orphan = gw.find_editor(remapped[1])
    assert orphan is not None
    assert orphan.parent_uid is None
