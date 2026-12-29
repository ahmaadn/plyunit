"""Kinematics verification tests migrated from examples/physics/."""

from __future__ import annotations

import importlib
import math

import pytest

from plyunit.core.units.node_unit import NodeUnit
from plyunit.core.units.scene_unit import SceneUnit
from plyunit.native import has_physics
from plyunit.services.physics import (
    BodyType,
    BoxShape,
    CircleShape,
    Physics,
    PhysicsBody,
    PolygonShape,
    SegmentShape,
    StaticBody,
)


def _make_physics(*, gravity: tuple[float, float] = (0.0, 900.0)) -> Physics:
    if not has_physics():
        pytest.skip("plyunit._native built without --rapier")
    return Physics(
        gravity=gravity,
        length_unit=100.0,
        sleep_time_threshold=0.5,
        idle_speed_threshold=10.0,
        iterations=4,
        damping=1.0,
    )


@pytest.fixture(autouse=True)
def isolated_registry(monkeypatch: pytest.MonkeyPatch):
    from plyunit.core.units.unit_registry import UnitRegistry

    registry = UnitRegistry()
    monkeypatch.setattr(importlib.import_module("plyunit.core.units.unit"), "units", registry)
    return registry


def test_moving_platform_finite_and_teleport_velocity_spike_behavior() -> None:
    physics = _make_physics()
    try:
        scene = SceneUnit(name="SmoothPlat")
        p_node = NodeUnit(name="Plat")
        p_node.transform.set_position(0.0, 100.0)
        p_body = p_node.add_component(PhysicsBody(body_type=BodyType.KINEMATIC, mass=1.0))
        p_body.add_shape(BoxShape(width=200.0, height=20.0, friction=1.0))

        b_node = NodeUnit(name="Crate")
        b_node.transform.set_position(0.0, 72.0)
        b_body = b_node.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        b_body.add_shape(BoxShape(width=28.0, height=28.0, friction=1.0))

        scene.root.attach(p_node)
        scene.root.attach(b_node)
        scene.sync_hierarchy_and_world_transforms()
        p_body.on_start()
        b_body.on_start()
        for step in range(90):
            p_node.transform.set_position(step * 2.0, 100.0)
            scene.sync_hierarchy_and_world_transforms()
            physics.step(1.0 / 60.0)
        bx, by = b_node.transform.world.position
        assert math.isfinite(bx) and math.isfinite(by)
    finally:
        physics.destroy()

    physics = _make_physics()
    try:
        scene = SceneUnit(name="TelePlat")
        p_node = NodeUnit(name="Plat")
        p_node.transform.set_position(0.0, 100.0)
        p_body = p_node.add_component(PhysicsBody(body_type=BodyType.KINEMATIC, mass=1.0))
        p_body.add_shape(BoxShape(width=200.0, height=20.0, friction=1.0))

        b_node = NodeUnit(name="Crate")
        b_node.transform.set_position(0.0, 74.0)
        b_body = b_node.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        b_body.add_shape(BoxShape(width=24.0, height=24.0, friction=1.0))

        scene.root.attach(p_node)
        scene.root.attach(b_node)
        scene.sync_hierarchy_and_world_transforms()
        p_body.on_start()
        b_body.on_start()
        for _ in range(30):
            physics.step(1.0 / 60.0)
        p_node.transform.set_position(0.0, 40.0)
        scene.sync_hierarchy_and_world_transforms()
        physics.step(1.0 / 60.0)
        vx, vy = b_body.velocity
        assert math.isfinite(vx) and math.isfinite(vy)
        assert abs(vy) <= 500.0
    finally:
        physics.destroy()


def test_move_and_collide_rotated_parent_sensor_microstep_and_polygon_limit() -> None:
    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        scene = SceneUnit(name="RotParent")
        parent = NodeUnit(name="Parent")
        parent.transform.set_rotation(90.0)
        parent.transform.recalc_world(None)
        child = NodeUnit(name="Child")
        body = child.add_component(PhysicsBody(body_type=BodyType.KINEMATIC, mass=1.0))
        body.add_shape(CircleShape(radius=10.0, friction=0.0))
        parent.attach(child)
        scene.root.attach(parent)
        child.transform.recalc_world(parent.transform.world)
        body.on_start()
        body.move_and_collide(50.0, 0.0)
        wx, wy = child.transform.world.position
        assert abs(wx - 50.0) < 1.0 and abs(wy) < 1.0
    finally:
        physics.destroy()

    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        physics.add_static(
            StaticBody(
                position=(50.0, 0.0),
                shapes=[BoxShape(width=20.0, height=80.0, friction=0.0, is_sensor=True)],
            )
        )
        scene = SceneUnit(name="SensorBlock")
        node = NodeUnit(name="Actor")
        body = node.add_component(PhysicsBody(body_type=BodyType.KINEMATIC, mass=1.0))
        body.add_shape(BoxShape(width=16.0, height=16.0, friction=0.0))
        scene.root.attach(node)
        body.on_start()
        assert body.move_and_collide(100.0, 0.0) is None
    finally:
        physics.clear_statics()
        physics.destroy()

    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        physics.add_static(StaticBody(position=(25.0, 0.0), shapes=[BoxShape(width=20.0, height=80.0, friction=0.0)]))
        scene = SceneUnit(name="MicroStep")
        node = NodeUnit(name="Actor")
        body = node.add_component(PhysicsBody(body_type=BodyType.KINEMATIC, mass=1.0))
        body.add_shape(BoxShape(width=20.0, height=20.0, friction=0.0))
        scene.root.attach(node)
        body.on_start()
        body.move_and_collide(10.0, 0.0)
        x_before = node.transform.world.position[0]
        col = body.move_and_collide(0.05, 0.0, safe_margin=0.1)
        x_after = node.transform.world.position[0]
        assert not (col is not None and abs(x_after - x_before) < 1e-6)
    finally:
        physics.clear_statics()
        physics.destroy()

    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        scene = SceneUnit(name="PolyOnly")
        node = NodeUnit(name="Actor")
        body = node.add_component(PhysicsBody(body_type=BodyType.KINEMATIC, mass=1.0))
        body.add_shape(PolygonShape(vertices=[(-10.0, 10.0), (10.0, 10.0), (0.0, -10.0)], friction=0.0))
        scene.root.attach(node)
        body.on_start()
        with pytest.raises(RuntimeError):
            body.move_and_collide(10.0, 0.0)
    finally:
        physics.destroy()


def test_move_and_slide_clamp_crevice_slopes_and_dynamic_limit() -> None:
    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        physics.add_static(StaticBody(position=(40.0, 0.0), shapes=[BoxShape(width=20.0, height=200.0, friction=0.0)]))
        scene = SceneUnit(name="WallFloor")
        node = NodeUnit(name="Player")
        body = node.add_component(PhysicsBody(body_type=BodyType.KINEMATIC, mass=1.0))
        body.add_shape(CircleShape(radius=10.0, friction=0.0))
        scene.root.attach(node)
        body.on_start()
        body.move_and_slide((300.0, 0.0), 0.2, up_direction=(0.0, -1.0), floor_max_angle_deg=110.0)
        assert not body.is_on_floor()
    finally:
        physics.clear_statics()
        physics.destroy()

    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        physics.add_static(
            StaticBody(
                position=(0.0, 0.0),
                shapes=[
                    SegmentShape(a=(-60.0, -20.0), b=(0.0, 40.0), radius=2.0, friction=0.0),
                    SegmentShape(a=(60.0, -20.0), b=(0.0, 40.0), radius=2.0, friction=0.0),
                ],
            )
        )
        scene = SceneUnit(name="Crevice")
        node = NodeUnit(name="Player")
        node.transform.set_position(0.0, -10.0)
        body = node.add_component(PhysicsBody(body_type=BodyType.KINEMATIC, mass=1.0))
        body.add_shape(CircleShape(radius=12.0, friction=0.0))
        scene.root.attach(node)
        body.on_start()
        for _ in range(60):
            body.move_and_slide((40.0, 200.0), 1.0 / 60.0)
        px, py = node.transform.world.position
        assert math.isfinite(px) and math.isfinite(py) and py < 35.0
    finally:
        physics.clear_statics()
        physics.destroy()

    for deg, exp_floor in ((25.0, True), (65.0, False)):
        physics = _make_physics(gravity=(0.0, 0.0))
        try:
            rad = math.radians(deg)
            physics.add_static(
                StaticBody(
                    position=(0.0, 0.0),
                    shapes=[
                        SegmentShape(
                            a=(-100.0 * math.cos(rad), -100.0 * math.sin(rad)),
                            b=(100.0 * math.cos(rad), 100.0 * math.sin(rad)),
                            radius=2.0,
                            friction=0.0,
                        )
                    ],
                )
            )
            scene = SceneUnit(name="Slope")
            node = NodeUnit(name="Player")
            node.transform.set_position(0.0, -40.0)
            body = node.add_component(PhysicsBody(body_type=BodyType.KINEMATIC, mass=1.0))
            body.add_shape(CircleShape(radius=10.0, friction=0.0))
            scene.root.attach(node)
            body.on_start()
            body.move_and_slide((0.0, 300.0), 0.25, floor_max_angle_deg=45.0)
            assert body.is_on_floor() is exp_floor
        finally:
            physics.clear_statics()
            physics.destroy()

    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        scene = SceneUnit(name="DynamicSlide")
        node = NodeUnit(name="Dyn")
        body = node.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        body.gravity_scale = 0.0
        body.add_shape(CircleShape(radius=10.0, friction=0.0))
        scene.root.attach(node)
        body.on_start()
        body.move_and_slide((600.0, 0.0), 0.1)
        assert node.transform.world.position[0] > 50.0
        # Documented known limit: move_and_slide sets pose directly on DYNAMIC bodies
        assert abs(body.velocity[0]) < 1.0
    finally:
        physics.destroy()


def test_teleport_wraparound_prestep_queries_and_dynamic_child() -> None:
    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        h = physics.create_body(
            position=(0.0, 0.0),
            rotation=179.5,
            body_type=BodyType.DYNAMIC,
            shapes=[BoxShape(width=20.0, height=40.0, friction=0.0)],
            mass=1.0,
            gravity_scale=0.0,
        )
        physics.set_angular_velocity(h, 60.0)
        physics.step(1.0 / 60.0)
        rec = next(r for r in physics.iter_body_states() if r.handle == h)
        _, _, mid = rec.interpolated(0.5)
        assert abs(abs(mid) - 180.0) < 3.0

        # Documented shortest-arc behavior when spin > 180 deg/step
        h2 = physics.create_body(
            position=(100.0, 0.0),
            rotation=0.0,
            body_type=BodyType.DYNAMIC,
            shapes=[BoxShape(width=20.0, height=40.0, friction=0.0)],
            mass=1.0,
            gravity_scale=0.0,
        )
        physics.set_angular_velocity(h2, 12600.0)
        physics.step(1.0 / 60.0)
        rec2 = next(r for r in physics.iter_body_states() if r.handle == h2)
        assert math.isfinite(rec2.interpolated(0.5)[2])
    finally:
        physics.destroy()

    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        h = physics.create_body(
            position=(0.0, 0.0),
            body_type=BodyType.KINEMATIC,
            shapes=[CircleShape(radius=20.0, friction=0.0)],
            mass=1.0,
        )
        physics.step(1.0 / 60.0)
        physics.set_body_state(h, position=(400.0, 0.0))
        assert len(physics.point_query(0.0, 0.0, max_distance=5.0)) == 0
        assert len(physics.point_query(400.0, 0.0, max_distance=5.0)) == 1
        assert len(physics.ray_cast((350.0, 0.0), (450.0, 0.0), radius=5.0)) == 1
        assert len(physics.shape_cast(CircleShape(radius=5.0, friction=0.0), (350.0, 0.0), (450.0, 0.0))) == 1
    finally:
        physics.destroy()

    physics = _make_physics(gravity=(0.0, 900.0))
    try:
        scene = SceneUnit(name="ChildFreeze")
        scene.load()
        parent = NodeUnit(name="DynParent")
        body = parent.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        body.add_shape(BoxShape(width=24.0, height=24.0, friction=0.5))
        child = NodeUnit(name="ChildSprite")
        child.transform.set_position(0.0, 20.0)
        parent.attach(child)
        scene.root.attach(parent)
        scene.sync_hierarchy_and_world_transforms()
        scene._dispatch_update(0.0)
        for _ in range(30):
            physics.step(1.0 / 60.0)
            scene.sync_hierarchy_and_world_transforms()
        py = parent.transform.world.position[1]
        cy = child.transform.world.position[1]
        assert abs(cy - (py + 20.0)) <= 1.0
    finally:
        physics.destroy()
