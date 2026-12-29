"""Joint verification tests migrated from examples/physics/."""

from __future__ import annotations

import importlib
import itertools
import math

import pytest

from plyunit.native import has_physics, load_physics
from plyunit.services.physics import BodyType, BoxShape, CircleShape, Physics


def _make_physics(*, gravity: tuple[float, float] = (0.0, 900.0), iterations: int = 4) -> Physics:
    if not has_physics():
        pytest.skip("plyunit._native built without --rapier")
    return Physics(
        gravity=gravity,
        length_unit=100.0,
        sleep_time_threshold=0.5,
        idle_speed_threshold=10.0,
        iterations=iterations,
        damping=1.0,
    )


def _is_finite_pair(pt: tuple[float, float] | None) -> bool:
    return pt is not None and math.isfinite(pt[0]) and math.isfinite(pt[1])


@pytest.fixture(autouse=True)
def isolated_registry(monkeypatch: pytest.MonkeyPatch):
    from plyunit.core.units.unit_registry import UnitRegistry

    registry = UnitRegistry()
    monkeypatch.setattr(importlib.import_module("plyunit.core.units.unit"), "units", registry)
    return registry


def _build_pendulum(physics: Physics, pivot_x: float, pivot_y: float, links: int, seg_len: float) -> list:
    anchor = physics.create_body(
        position=(pivot_x, pivot_y),
        body_type=BodyType.KINEMATIC,
        shapes=[CircleShape(radius=6.0, friction=0.0)],
        mass=1.0,
    )
    handles = [anchor]
    prev = anchor
    for i in range(links):
        bob = physics.create_body(
            position=(pivot_x + (i + 1) * seg_len, pivot_y),
            body_type=BodyType.DYNAMIC,
            shapes=[CircleShape(radius=12.0, friction=0.0)],
            mass=1.0,
            linear_damping=0.0,
            angular_damping=0.0,
        )
        physics.add_pin_joint(prev, bob, anchor_a=(0.0, 0.0), anchor_b=(-seg_len, 0.0))
        prev = bob
        handles.append(bob)
    return handles


def test_pin_pendulums_drift_and_self_joint_safety() -> None:
    seg_len = 55.0
    physics = _make_physics()
    try:
        one_link = _build_pendulum(physics, 200.0, 0.0, 1, seg_len)
        two_link = _build_pendulum(physics, 500.0, 0.0, 2, seg_len)
        max_err = 0.0
        for _ in range(600):
            physics.step(1.0 / 60.0)
            for chain in (one_link, two_link):
                for a, b in itertools.pairwise(chain):
                    pa = physics.get_position(a)
                    pb = physics.get_position(b)
                    assert _is_finite_pair(pa) and _is_finite_pair(pb)
                    assert pa is not None and pb is not None
                    max_err = max(max_err, abs(math.hypot(pb[0] - pa[0], pb[1] - pa[1]) - seg_len))
        assert max_err < 3.0
    finally:
        physics.destroy()

    physics = _make_physics()
    try:
        chain = _build_pendulum(physics, 0.0, 0.0, 15, 22.0)
        for _ in range(240):
            physics.step(1.0 / 60.0)
        max_sep_err = 0.0
        for a, b in itertools.pairwise(chain):
            pa = physics.get_position(a)
            pb = physics.get_position(b)
            assert _is_finite_pair(pa) and _is_finite_pair(pb)
            assert pa is not None and pb is not None
            max_sep_err = max(max_sep_err, abs(math.hypot(pb[0] - pa[0], pb[1] - pa[1]) - 22.0))
        assert max_sep_err < 5.0
    finally:
        physics.destroy()

    physics = _make_physics()
    try:
        a = physics.create_body(
            position=(0.0, 0.0),
            body_type=BodyType.DYNAMIC,
            shapes=[CircleShape(radius=12.0, friction=0.0)],
            mass=1.0,
        )
        try:
            physics.add_pin_joint(a, a, anchor_a=(0.0, 0.0), anchor_b=(10.0, 0.0))
            physics.step(1.0 / 60.0)
            assert _is_finite_pair(physics.get_position(a))
        except ValueError:
            pass
    finally:
        physics.destroy()


def test_distance_spring_stiffness_validation_and_rotated_auto_length() -> None:
    max_by_k: dict[float, float] = {}
    for k in (100.0, 1000.0, 50000.0):
        physics = _make_physics()
        try:
            top = physics.create_body(
                position=(0.0, 0.0),
                body_type=BodyType.KINEMATIC,
                shapes=[CircleShape(radius=8.0, friction=0.0)],
                mass=1.0,
            )
            bot = physics.create_body(
                position=(0.0, 100.0),
                body_type=BodyType.DYNAMIC,
                shapes=[CircleShape(radius=14.0, friction=0.0)],
                mass=10.0,
            )
            physics.add_distance_joint(top, bot, rest_length=100.0, stiffness=k, damping=5.0)
            max_len = 100.0
            for _ in range(180):
                physics.step(1.0 / 60.0)
                pos = physics.get_position(bot)
                if pos is not None:
                    max_len = max(max_len, math.hypot(pos[0], pos[1]))
            max_by_k[k] = max_len
        finally:
            physics.destroy()

    assert max_by_k[100.0] > max_by_k[1000.0] > max_by_k[50000.0]
    assert max_by_k[50000.0] - 100.0 <= 2.0

    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        a = physics.create_body(
            position=(0.0, 0.0),
            rotation=90.0,
            body_type=BodyType.KINEMATIC,
            shapes=[CircleShape(radius=8.0, friction=0.0)],
            mass=1.0,
        )
        b = physics.create_body(
            position=(100.0, 0.0),
            body_type=BodyType.DYNAMIC,
            shapes=[CircleShape(radius=8.0, friction=0.0)],
            mass=1.0,
            gravity_scale=0.0,
        )
        for bad_k in (0.0, -50.0):
            with pytest.raises(ValueError):
                physics.add_distance_joint(a, b, rest_length=100.0, stiffness=bad_k, damping=5.0)

        physics.add_distance_joint(a, b, anchor_a=(40.0, 0.0), stiffness=1000.0, damping=1.0)
        for _ in range(30):
            physics.step(1.0 / 60.0)
        pb = physics.get_position(b) or (100.0, 0.0)
        assert math.hypot(pb[0], pb[1] - 40.0) >= 95.0
    finally:
        physics.destroy()


@pytest.mark.parametrize("links", [10, 20, 40, 80])
def test_suspension_bridge_link_counts_stable(links: int) -> None:
    physics = _make_physics(iterations=4)
    try:
        span = 22.0
        left_post = physics.create_body(
            position=(0.0, 0.0),
            body_type=BodyType.KINEMATIC,
            shapes=[BoxShape(width=20.0, height=20.0, friction=0.8)],
            mass=1.0,
        )
        right_post = physics.create_body(
            position=((links + 1) * span, 0.0),
            body_type=BodyType.KINEMATIC,
            shapes=[BoxShape(width=20.0, height=20.0, friction=0.8)],
            mass=1.0,
        )
        nodes = [left_post]
        prev = left_post
        for i in range(links):
            plank = physics.create_body(
                position=((i + 1) * span, 0.0),
                body_type=BodyType.DYNAMIC,
                shapes=[BoxShape(width=span * 0.85, height=10.0, friction=0.7)],
                mass=1.0,
            )
            physics.add_pin_joint(prev, plank, anchor_a=(span * 0.5, 0.0), anchor_b=(-span * 0.5, 0.0))
            prev = plank
            nodes.append(plank)
        physics.add_pin_joint(prev, right_post, anchor_a=(span * 0.5, 0.0), anchor_b=(-span * 0.5, 0.0))
        nodes.append(right_post)

        physics.create_body(
            position=((links + 1) * span * 0.5, -90.0),
            body_type=BodyType.DYNAMIC,
            shapes=[CircleShape(radius=22.0, friction=0.5)],
            mass=15.0,
        )
        for _ in range(180):
            physics.step(1.0 / 60.0)

        max_gap = 0.0
        for a, b in itertools.pairwise(nodes):
            pa = physics.get_position(a)
            pb = physics.get_position(b)
            assert _is_finite_pair(pa) and _is_finite_pair(pb)
            assert pa is not None and pb is not None
            max_gap = max(max_gap, abs(math.hypot(pb[0] - pa[0], pb[1] - pa[1]) - span))
        assert max_gap < 15.0
    finally:
        physics.destroy()


def test_orphan_joint_map_pruned_on_remove_body() -> None:
    if not has_physics():
        pytest.skip("plyunit._native built without --rapier")
    world = load_physics().NativePhysicsWorld(gravity_x=0.0, gravity_y=900.0)
    circle_spec = (
        0,
        (0.0, 0.0),
        (10.0, 0.0, 0.0, 0.0, 0.0),
        None,
        False,
        0.5,
        0.0,
        (1, 0xFFFFFFFF, 0),
        False,
        0,
        0,
    )
    last_joint_id = 0
    for i in range(500):
        ha = 1 + i * 2
        hb = 2 + i * 2
        world.add_body(ha, 0, 0.0, 0.0, 0.0, 1.0, False, 1.0, 0.0, 0.0, [circle_spec])
        world.add_body(hb, 0, 30.0, 0.0, 0.0, 1.0, False, 1.0, 0.0, 0.0, [circle_spec])
        last_joint_id = world.add_pin_joint(ha, hb, 0.0, 0.0, 0.0, 0.0)
        world.remove_body(ha)
        world.remove_body(hb)

    world.remove_joint(last_joint_id)
    assert world.joint_count() == 0


def test_add_distance_joint_default_stiffness_works() -> None:
    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        a = physics.create_body(
            position=(0.0, 0.0),
            body_type=BodyType.KINEMATIC,
            shapes=[CircleShape(radius=8.0, friction=0.0)],
            mass=1.0,
        )
        b = physics.create_body(
            position=(50.0, 0.0),
            body_type=BodyType.DYNAMIC,
            shapes=[CircleShape(radius=8.0, friction=0.0)],
            mass=1.0,
        )
        jh = physics.add_distance_joint(a, b)
        assert physics._world.joint_count() == 1
        physics.step(1.0 / 60.0)
        physics.remove_joint(jh)
        assert physics._world.joint_count() == 0
    finally:
        physics.destroy()


def test_physics_joint_handle_liveness_and_cleanup() -> None:
    from plyunit.core.units.node_unit import NodeUnit
    from plyunit.core.units.scene_unit import SceneUnit
    from plyunit.services.physics import PhysicsBody, PhysicsJoint

    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        scene = SceneUnit("joint_scene")
        node_a = NodeUnit("a")
        node_a.transform.set_position(0.0, 0.0)
        body_a = node_a.add_component(PhysicsBody(body_type=BodyType.KINEMATIC, mass=1.0))
        body_a.add_shape(CircleShape(radius=8.0, friction=0.0))

        node_b = NodeUnit("b")
        node_b.transform.set_position(40.0, 0.0)
        body_b = node_b.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        body_b.add_shape(CircleShape(radius=8.0, friction=0.0))

        joint = node_a.add_component(PhysicsJoint(kind="distance", target=node_b))
        scene.root.attach(node_a)
        scene.root.attach(node_b)

        joint.on_start()
        assert joint.is_attached is True
        assert joint.handle is not None
        assert physics._world.joint_count() == 1

        joint.on_destroy()
        assert joint.is_attached is False
        assert joint.handle is None
        assert physics._world.joint_count() == 0

        # Reattach and verify destroying target body marks handle dead.
        joint.recreate()
        assert joint.is_attached is True
        physics.unregister_body(body_b)
        assert joint.handle is None
        assert joint.is_attached is False
    finally:
        physics.destroy()
