"""Tests for VisibleOnScreenNotifier2D node."""

from __future__ import annotations

import math

import pytest

from plyunit.core.units.node_unit import NodeUnit
from plyunit.core.units.scene_unit import SceneUnit
from plyunit.nodes.camera2d import Camera2D
from plyunit.nodes.visibility_notifier import VisibleOnScreenNotifier2D


def test_visible_on_screen_notifier_edge_triggered() -> None:
    scene = SceneUnit("VisScene")
    scene.load()
    cam = Camera2D("Cam", size=(100, 100), current=True)
    scene.root.attach(cam)
    cam.transform.set_position(0.0, 0.0)

    holder = NodeUnit("Holder")
    notifier = VisibleOnScreenNotifier2D(rect=(-5.0, -5.0, 10.0, 10.0))
    entered: list[int] = []
    exited: list[int] = []
    notifier.screen_entered.connect(lambda: entered.append(1))
    notifier.screen_exited.connect(lambda: exited.append(1))

    holder.attach(notifier)
    scene.root.attach(holder)
    scene.sync_hierarchy_and_world_transforms()
    assert notifier.refresh() is True
    assert len(entered) == 0  # initial state set in on_ready

    holder.transform.set_position(500.0, 500.0)
    scene.sync_hierarchy_and_world_transforms()
    assert notifier.refresh() is False
    assert len(exited) == 1

    holder.transform.set_position(0.0, 0.0)
    scene.sync_hierarchy_and_world_transforms()
    assert notifier.refresh() is True
    assert len(entered) == 1


def test_visible_on_screen_notifier_bounds_lifecycle_and_guards() -> None:
    with pytest.raises(ValueError):
        VisibleOnScreenNotifier2D(rect=(0.0, 0.0, -1.0, 5.0))

    # rect=None without parent bounds falls back to point at world position
    n_none = VisibleOnScreenNotifier2D(rect=None)
    assert n_none.rect is None
    assert n_none.is_on_screen() is False
    n_none.transform.set_position(12.0, 34.0)
    assert n_none.world_bounds() == (12.0, 34.0, 0.0, 0.0)
    assert n_none.refresh() is False  # no scene tree

    # rect=None uses parent get_render_bounds() when available
    class BoundedParent(NodeUnit):
        def get_render_bounds(self) -> tuple[float, float, float, float] | None:
            return (1.0, 2.0, 30.0, 40.0)

    parent = BoundedParent("Parent")
    parent.attach(n_none)
    assert n_none.world_bounds() == (1.0, 2.0, 30.0, 40.0)

    # rect setter & rotated world bounds
    n_none.rect = (0.0, 0.0, 10.0, 20.0)
    assert n_none.rect == (0.0, 0.0, 10.0, 20.0)
    n_none.transform.set_position(0.0, 0.0)
    n_none.transform.set_rotation(90.0)
    n_none.transform.recalc_world(parent.transform.world)
    bx, by, bw, bh = n_none.world_bounds()
    assert math.isclose(bx, -20.0, abs_tol=1e-5)
    assert math.isclose(by, 0.0, abs_tol=1e-5)
    assert math.isclose(bw, 20.0, abs_tol=1e-5)
    assert math.isclose(bh, 10.0, abs_tol=1e-5)

    # lifecycle guards: no active camera, disabled, exit_tree cleanup
    scene = SceneUnit("VisGuardScene")
    scene.load()
    notifier = VisibleOnScreenNotifier2D(rect=(0.0, 0.0, 10.0, 10.0))
    scene.root.attach(notifier)
    assert notifier in scene._visibility_notifiers
    assert notifier.refresh() is False  # no active camera

    notifier.enabled = False
    assert notifier.refresh() is False

    scene.root.detach(notifier)
    assert notifier not in scene._visibility_notifiers
    assert notifier.is_on_screen() is False
