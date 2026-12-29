from __future__ import annotations

import math

import pytest

from plyunit.core.units.node_unit import NodeUnit
from plyunit.core.units.scene_unit import SceneUnit
from plyunit.nodes.camera2d import Camera2D
from plyunit.nodes.canvas_layer import CanvasLayer
from plyunit.nodes.parallax2d import Parallax2D
from plyunit.nodes.path2d import Path2D
from plyunit.nodes.visibility_notifier import VisibleOnScreenNotifier2D
from plyunit.utils.math.curve2d import Curve2D


def test_canvas_layer_transforms_and_zero_scale() -> None:
    cl = CanvasLayer(layer=5, offset=(10.0, 20.0), scale=(2.0, 4.0))
    sx, sy = cl.layer_to_screen(3.0, 5.0)
    assert (sx, sy) == (16.0, 40.0)
    assert cl.screen_to_layer(sx, sy) == (3.0, 5.0)

    cl.scale = (0.0, 1.0)
    with pytest.raises(ValueError):
        cl.screen_to_layer(0.0, 0.0)


def test_parallax2d_offset_and_tiling() -> None:
    with pytest.raises(ValueError):
        Parallax2D(scroll_scale=(0.5, 0.5), repeat_size=(-10.0, 0.0))
    with pytest.raises(ValueError):
        Parallax2D(scroll_scale=(0.5, 0.5), repeat_size=(100.0, 0.0), repeat_times=0)

    p = Parallax2D(
        scroll_scale=(0.5, 0.5),
        autoscroll=(10.0, 0.0),
        repeat_size=(100.0, 0.0),
        repeat_times=3,
    )
    p.update(1.0)
    tiles = p.tile_offsets((0.0, 0.0))
    assert len(tiles) == 3
    assert math.isclose(tiles[1][0] - tiles[0][0], 100.0)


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


def test_curve2d_and_path2d_sampling() -> None:
    curve = Curve2D(bake_interval=2.0)
    curve.add_point((0.0, 0.0))
    curve.add_point((100.0, 0.0))
    assert math.isclose(curve.get_baked_length(), 100.0, abs_tol=1e-3)
    pt = curve.sample_distance(50.0, cubic=False)
    assert math.isclose(pt[0], 50.0, abs_tol=1e-3)
    assert math.isclose(curve.closest_distance((40.0, 10.0)), 40.0, abs_tol=1e-3)

    path = Path2D("P", curve=curve)
    path.transform.set_position(10.0, 20.0)
    wx, wy = path.sample_world_position(25.0, cubic=False)
    assert math.isclose(wx, 35.0, abs_tol=1e-3)
    assert math.isclose(wy, 20.0, abs_tol=1e-3)
