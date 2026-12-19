from __future__ import annotations

import sys
from pathlib import Path

import pytest

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.commands.add_component import (  # noqa: E402
    AddComponentCommand,
    RemoveComponentCommand,
)
from scripts.core.commands.create_node import CreateNodeCommand  # noqa: E402
from scripts.core.commands.delete_node import DeleteNodeCommand  # noqa: E402
from scripts.core.commands.reparent_node import ReparentNodeCommand  # noqa: E402
from scripts.core.commands.set_property import (  # noqa: E402
    RenameNodeCommand,
    SetPropertyCommand,
)
from scripts.core.errors import NodeNotFoundError  # noqa: E402
from scripts.core.history import History  # noqa: E402
from scripts.core.models.scene_components import Label, Sprite, Transform2D  # noqa: E402
from scripts.core.node_ref import NodeRef  # noqa: E402
from scripts.editor_nodes.gizmos.resize import ResizeGizmo  # noqa: E402
from scripts.editor_nodes.gizmos.translate import TranslateGizmo  # noqa: E402
from scripts.services.history_service import HistoryService  # noqa: E402
from scripts.services.scene_gateway import SceneGateway  # noqa: E402


def test_create_delete_subtree_undo_preserves_hierarchy_and_components() -> None:
    gw = SceneGateway()
    history = History(gw)

    create_root = CreateNodeCommand(kind="sprite", name="Hero")
    history.execute(create_root)
    assert create_root.created_uid is not None
    root_uid = create_root.created_uid

    create_child = CreateNodeCommand(
        kind="label", parent=NodeRef(root_uid), name="NameTag"
    )
    history.execute(create_child)
    assert create_child.created_uid is not None
    child_uid = create_child.created_uid

    child = gw.find_editor(child_uid)
    assert child is not None
    label = child.get_component(Label)
    assert label is not None
    history.execute(
        SetPropertyCommand(NodeRef(child_uid), Label, "text", "Label", "Alice")
    )
    assert label.text == "Alice"

    # Delete root -> removes subtree; undo restores BOTH root and child + components.
    history.execute(DeleteNodeCommand(ref=NodeRef(root_uid), kind="sprite"))
    assert gw.find_editor(root_uid) is None
    assert gw.find_editor(child_uid) is None

    history.undo()
    restored_root = gw.find_editor(root_uid)
    restored_child = gw.find_editor(child_uid)
    assert restored_root is not None
    assert restored_root.name == "Hero"
    assert restored_child is not None
    assert restored_child.parent_uid == root_uid
    restored_label = restored_child.get_component(Label)
    assert restored_label is not None
    assert restored_label.text == "Alice"


def test_reparent_anti_cycle_and_undo() -> None:
    gw = SceneGateway()
    history = History(gw)

    a_uid = gw.create_node("node", None, name="A")
    b_uid = gw.create_node("node", a_uid, name="B")
    c_uid = gw.create_node("node", None, name="C")

    with pytest.raises(ValueError):
        history.execute(
            ReparentNodeCommand(
                ref=NodeRef(a_uid),
                old_parent=None,
                new_parent=NodeRef(b_uid),
            )
        )

    history.execute(
        ReparentNodeCommand(
            ref=NodeRef(b_uid),
            old_parent=NodeRef(a_uid),
            new_parent=NodeRef(c_uid),
            old_index=0,
        )
    )
    assert gw.find_editor(b_uid) is not None
    assert gw.find_editor(b_uid).parent_uid == c_uid  # type: ignore[union-attr]

    history.undo()
    assert gw.find_editor(b_uid).parent_uid == a_uid  # type: ignore[union-attr]


def test_add_remove_component_and_rename_commands() -> None:
    gw = SceneGateway()
    history = History(gw)
    uid = gw.create_node("node", None, name="Box")
    ref = NodeRef(uid)

    sprite = Sprite(asset_id="box_tex", width=40.0, height=40.0)
    history.execute(AddComponentCommand(ref=ref, component=sprite))
    assert gw.find_editor(uid).get_component(Sprite) is sprite  # type: ignore[union-attr]

    history.execute(RemoveComponentCommand(ref=ref, component=sprite))
    assert gw.find_editor(uid).get_component(Sprite) is None  # type: ignore[union-attr]

    history.undo()
    assert gw.find_editor(uid).get_component(Sprite) is sprite  # type: ignore[union-attr]

    history.begin_gesture()
    history.execute(RenameNodeCommand(ref=ref, old_name="Box", new_name="Crate"))
    history.execute(RenameNodeCommand(ref=ref, old_name="Crate", new_name="Barrel"))
    history.end_gesture()
    assert gw.find_editor(uid).name == "Barrel"  # type: ignore[union-attr]
    history.undo()
    assert gw.find_editor(uid).name == "Box"  # type: ignore[union-attr]


def test_translate_and_resize_gizmo_gesture_coalescing() -> None:
    gw = SceneGateway()
    history = HistoryService(gw)
    uid = gw.create_node("sprite", None, name="Mover")
    node = gw.find_editor(uid)
    assert node is not None
    t = node.get_component(Transform2D)
    s = node.get_component(Sprite)
    assert t is not None and s is not None

    move = TranslateGizmo()
    assert move.handle_pointer(
        (0.0, 0.0), pressed=True, down=True, released=False, node=node, history=history
    )
    assert move.is_dragging
    move.handle_pointer(
        (10.0, 5.0),
        pressed=False,
        down=True,
        released=False,
        node=node,
        history=history,
    )
    move.handle_pointer(
        (25.0, 15.0),
        pressed=False,
        down=True,
        released=False,
        node=node,
        history=history,
    )
    move.handle_pointer(
        (25.0, 15.0),
        pressed=False,
        down=False,
        released=True,
        node=node,
        history=history,
    )
    assert not move.is_dragging
    assert (t.x, t.y) == (25.0, 15.0)
    assert history.undo_count == 1
    history.undo()
    assert (t.x, t.y) == (0.0, 0.0)

    resize = ResizeGizmo()
    # Bottom-right corner starts at (32, 32)
    assert resize.handle_pointer(
        (32.0, 32.0),
        pressed=True,
        down=True,
        released=False,
        node=node,
        history=history,
    )
    resize.handle_pointer(
        (48.0, 40.0),
        pressed=False,
        down=True,
        released=False,
        node=node,
        history=history,
    )
    resize.handle_pointer(
        (64.0, 56.0),
        pressed=False,
        down=True,
        released=False,
        node=node,
        history=history,
    )
    resize.handle_pointer(
        (64.0, 56.0),
        pressed=False,
        down=False,
        released=True,
        node=node,
        history=history,
    )
    assert (s.width, s.height) == (64.0, 56.0)
    assert history.undo_count == 1
    history.undo()
    assert (s.width, s.height) == (32.0, 32.0)


def test_reparent_missing_target_parent_raises_not_found() -> None:
    from scripts.core.node_ref import NodeUid

    gw = SceneGateway()
    history = History(gw)
    a_uid = gw.create_node("node", None, name="A")
    with pytest.raises(NodeNotFoundError):
        history.execute(
            ReparentNodeCommand(
                ref=NodeRef(a_uid),
                old_parent=None,
                new_parent=NodeRef(NodeUid(999)),
            )
        )


def test_resize_gizmo_tl_corner_pins_bottom_right() -> None:
    gw = SceneGateway()
    history = HistoryService(gw)
    uid = gw.create_node("sprite", None, name="Anchored")
    node = gw.find_editor(uid)
    assert node is not None
    t = node.get_component(Transform2D)
    s = node.get_component(Sprite)
    assert t is not None and s is not None
    t.x = 100.0
    t.y = 100.0
    node.sync_transform()

    resize = ResizeGizmo()
    # Top-left corner at (100, 100) dragged to (84, 90) -> right/bottom pinned at (132, 132)
    assert resize.handle_pointer(
        (100.0, 100.0),
        pressed=True,
        down=True,
        released=False,
        node=node,
        history=history,
    )
    resize.handle_pointer(
        (84.0, 90.0),
        pressed=False,
        down=True,
        released=False,
        node=node,
        history=history,
    )
    resize.handle_pointer(
        (84.0, 90.0),
        pressed=False,
        down=False,
        released=True,
        node=node,
        history=history,
    )
    assert (t.x, t.y) == (84.0, 90.0)
    assert (s.width, s.height) == (48.0, 42.0)
    assert (t.x + s.width, t.y + s.height) == (132.0, 132.0)
    assert history.undo_count == 1
    history.undo()
    assert (t.x, t.y) == (100.0, 100.0)
    assert (s.width, s.height) == (32.0, 32.0)


def test_selection_prune_drops_deleted_descendants() -> None:
    from scripts.services.selection_service import SelectionService

    gw = SceneGateway()
    sel = SelectionService(gw)
    parent_uid = gw.create_node("node", None, name="Parent")
    child_uid = gw.create_node("label", parent_uid, name="Child")
    sel.set([NodeRef(child_uid)])

    gw.remove(parent_uid)
    assert sel.refs() == (NodeRef(child_uid),)
    sel.prune()
    assert sel.refs() == ()


def test_map_canvas_draws_both_sprite_and_label_and_cancels_gizmo_on_space() -> None:
    from unittest.mock import MagicMock, patch

    from scripts.core.models.map_document import MapDocument
    from scripts.editor_nodes.map_canvas import MapCanvas
    from scripts.services.selection_service import SelectionService

    gw = SceneGateway()
    history = HistoryService(gw)
    sel = SelectionService(gw)
    uid = gw.create_node("sprite", None, name="Hero")
    node = gw.find_editor(uid)
    assert node is not None
    node.attach_component(Label(text="HeroTag"))
    sel.set([NodeRef(uid)])

    canvas = MapCanvas()
    canvas.gateway = gw
    canvas.history = history
    canvas.selection = sel
    doc = MapDocument.new_empty()
    canvas.project = MagicMock()
    canvas.project.workspace.active = doc
    canvas.camera = MagicMock()
    canvas.camera.effective_zoom.return_value = 1.0
    canvas.camera.screen_to_world.return_value = (0.0, 0.0)
    canvas.mouse = MagicMock()
    canvas.mouse.position = (0.0, 0.0)
    canvas.mouse.is_pressed.return_value = False
    canvas.mouse.is_down.return_value = False
    canvas.mouse.is_released.return_value = False
    canvas.mouse.get_wheel_move.return_value = 0.0
    canvas.input = MagicMock()
    canvas.input.is_down.return_value = True  # Space held

    # Start a translate drag then press Space -> cancels gizmo & ends gesture
    assert canvas.translate_gizmo.handle_pointer(
        (0.0, 0.0),
        pressed=True,
        down=True,
        released=False,
        node=node,
        history=history,
    )
    assert canvas.translate_gizmo.is_dragging
    assert history.in_gesture
    canvas.update(0.016)
    assert not canvas.translate_gizmo.is_dragging
    assert not history.in_gesture

    # Verify both Sprite placeholder and Label text are drawn
    tf = node.get_component(Transform2D)
    assert tf is not None
    drawn_texts: list[str] = []
    with (
        patch("scripts.editor_nodes.map_canvas.pr.draw_rectangle"),
        patch("scripts.editor_nodes.map_canvas.pr.draw_rectangle_lines_ex"),
        patch("scripts.editor_nodes.map_canvas.pr.Color", side_effect=lambda *a: a),
        patch("scripts.editor_nodes.map_canvas.pr.Rectangle", side_effect=lambda *a: a),
        patch(
            "scripts.editor_nodes.map_canvas.pr.draw_text",
            side_effect=lambda text, *a: drawn_texts.append(text),
        ),
    ):
        canvas._draw_node(node, tf, 1.0)
    assert "Hero" in drawn_texts
    assert "HeroTag" in drawn_texts
