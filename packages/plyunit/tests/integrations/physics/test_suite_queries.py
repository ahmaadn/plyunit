"""Query and sensor verification tests migrated from examples/physics/."""

from __future__ import annotations

import importlib

import pytest

from plyunit.core.units.node_unit import NodeUnit
from plyunit.core.units.scene_unit import SceneUnit
from plyunit.native import has_physics
from plyunit.services.physics.nodes import RayCast2D, ShapeCast2D
from plyunit.services.physics import (
    AABB,
    BodyType,
    BoxShape,
    CircleShape,
    CollisionFilter,
    Physics,
    PhysicsArea,
    PhysicsBody,
    SegmentShape,
    StaticBody,
)


def _make_physics() -> Physics:
    if not has_physics():
        pytest.skip("plyunit._native built without --rapier")
    return Physics(
        gravity=(0.0, 0.0),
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


def test_point_area_exact_and_fast_aabb_zero_filter() -> None:
    physics = _make_physics()
    try:
        circle = StaticBody(
            position=(100.0, 100.0),
            shapes=[CircleShape(radius=50.0, friction=0.0)],
        )
        physics.add_static(circle)
        assert circle not in physics.area_query(AABB(140.0, 140.0, 155.0, 155.0))

        diag = StaticBody(
            position=(0.0, 0.0),
            shapes=[SegmentShape(a=(300.0, 100.0), b=(400.0, 200.0), radius=1.0, friction=0.0)],
        )
        physics.add_static(diag)
        assert diag not in physics.area_query(AABB(385.0, 100.0, 400.0, 115.0))

        ghost_h = physics.create_body(
            position=(600.0, 100.0),
            body_type=BodyType.KINEMATIC,
            shapes=[BoxShape(width=40.0, height=40.0, friction=0.0)],
            mass=1.0,
            filter=CollisionFilter(layer=0, mask=0, group=0),
        )
        physics.step(1.0 / 60.0)
        fast_all = physics.query_aabb_fast(AABB(570.0, 70.0, 630.0, 130.0))
        assert any(getattr(x, "handle", None) == ghost_h for x in fast_all)

        assert circle in physics.point_query(100.0, 100.0, max_distance=0.0)
        assert circle in physics.point_query(156.0, 100.0, max_distance=10.0)
        assert circle not in physics.point_query(165.0, 100.0, max_distance=5.0)
    finally:
        physics.clear_statics()
        physics.destroy()


def test_raycast_sweep_detailed_inside_and_zero_length() -> None:
    physics = _make_physics()
    try:
        w1 = StaticBody(position=(200.0, 0.0), shapes=[BoxShape(width=40.0, height=80.0, friction=0.0)])
        w2 = StaticBody(position=(340.0, 0.0), shapes=[BoxShape(width=40.0, height=80.0, friction=0.0)])
        physics.add_static(w1)
        physics.add_static(w2)

        hits0 = physics.ray_cast((0.0, 0.0), (500.0, 0.0), radius=0.0)
        assert len(hits0) == 2
        assert hits0[0][0] is w1 and hits0[1][0] is w2
        assert hits0[0][1] < hits0[1][1]
        assert abs(hits0[0][1] * 500.0 - 180.0) < 1.5

        hits_r = physics.ray_cast((0.0, 0.0), (500.0, 0.0), radius=10.0)
        det_r = physics.ray_cast_detailed((0.0, 0.0), (500.0, 0.0), radius=10.0)
        assert abs(hits_r[0][1] * 500.0 - 170.0) < 1.5
        assert abs(det_r[0][2][0] - 180.0) < 1.5

        inside = physics.ray_cast((200.0, 0.0), (400.0, 0.0), radius=0.0)
        assert inside
        assert inside[0][0] is w1
        # Documented parry2d solid=true limit: alpha == 0.0
        assert inside[0][1] == 0.0

        assert physics.ray_cast((200.0, 0.0), (200.0, 0.0), radius=0.0) == []
    finally:
        physics.clear_statics()
        physics.destroy()


def test_shapecast_matches_real_collider_and_penetration() -> None:
    physics = _make_physics()
    try:
        wall = StaticBody(position=(260.0, 200.0), shapes=[BoxShape(width=40.0, height=40.0, friction=0.0)])
        physics.add_static(wall)

        c_hits = physics.shape_cast(CircleShape(radius=20.0, friction=0.0), (100.0, 200.0), (350.0, 200.0))
        assert abs(100.0 + c_hits[0].fraction * 250.0 - 220.0) < 1.0

        b_hits = physics.shape_cast(
            BoxShape(width=40.0, height=40.0, friction=0.0), (100.0, 200.0), (350.0, 200.0)
        )
        assert abs(100.0 + b_hits[0].fraction * 250.0 - 220.0) < 1.0

        rounded = BoxShape(width=20.0, height=20.0, radius=6.0, friction=0.0)
        r_hits = physics.shape_cast(rounded, (100.0, 200.0), (350.0, 200.0))
        rx_cast = 100.0 + r_hits[0].fraction * 250.0
        rb = physics.create_body(position=(100.0, 400.0), body_type=BodyType.KINEMATIC, shapes=[rounded], mass=1.0)
        physics.step(1.0 / 60.0)
        bnds = list(next(r for r in physics.iter_body_states() if r.handle == rb).shape_bounds)
        expected_x = 240.0 - bnds[0].width * 0.5
        assert abs(rx_cast - expected_x) <= 1.0

        r_corner = physics.shape_cast(
            BoxShape(width=20.0, height=20.0, radius=9.0, friction=0.0), (100.0, 171.0), (350.0, 171.0)
        )
        s_corner = physics.shape_cast(
            BoxShape(width=20.0, height=20.0, radius=0.0, friction=0.0), (100.0, 171.0), (350.0, 171.0)
        )
        assert r_corner[0].fraction > s_corner[0].fraction

        pen_hits = physics.shape_cast(CircleShape(radius=20.0, friction=0.0), (260.0, 200.0), (350.0, 200.0))
        assert len(pen_hits) >= 1
    finally:
        physics.clear_statics()
        physics.destroy()


def test_area_monitoring_monitorable_and_static_arbiter_hygiene() -> None:
    physics = _make_physics()
    try:
        scene = SceneUnit(name="MonitorScene")
        z_node = NodeUnit(name="Zone")
        area = z_node.add_component(PhysicsArea(name="Zone"))
        area.monitoring = False
        area.add_shape(BoxShape(width=80.0, height=80.0, friction=0.0))
        entered: list[object] = []
        area.on_body_entered.connect(lambda b: entered.append(b))

        b_node = NodeUnit(name="Ball")
        body = b_node.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        body.gravity_scale = 0.0
        body.add_shape(CircleShape(radius=12.0, friction=0.0))
        scene.root.attach(z_node)
        scene.root.attach(b_node)
        area.on_start()
        body.on_start()
        physics.step(1.0 / 60.0)
        assert len(entered) == 0
        area.monitoring = True
        physics.step(1.0 / 60.0)
        assert body in entered
    finally:
        physics.destroy()

    physics = _make_physics()
    try:
        scene = SceneUnit(name="MonitorableScene")
        a1_n = NodeUnit(name="A1")
        a1 = a1_n.add_component(PhysicsArea(name="A1"))
        a1.add_shape(BoxShape(width=60.0, height=60.0, friction=0.0))
        seen: list[object] = []
        a1.on_area_entered.connect(lambda a: seen.append(a))

        a2_n = NodeUnit(name="A2")
        a2 = a2_n.add_component(PhysicsArea(name="A2"))
        a2.monitorable = False
        a2.add_shape(BoxShape(width=60.0, height=60.0, friction=0.0))
        scene.root.attach(a1_n)
        scene.root.attach(a2_n)
        a1.on_start()
        a2.on_start()
        physics.step(1.0 / 60.0)
        assert a2 not in seen
    finally:
        physics.destroy()

    physics = _make_physics()
    try:
        physics.add_static(StaticBody(position=(0.0, 0.0), shapes=[BoxShape(width=40.0, height=40.0, friction=0.0)]))
        scene = SceneUnit(name="AreaStaticScene")
        zn = NodeUnit(name="Zone")
        area = zn.add_component(PhysicsArea(name="Zone"))
        area.add_shape(BoxShape(width=80.0, height=80.0, friction=0.0))
        scene.root.attach(zn)
        area.on_start()
        physics.step(1.0 / 60.0)
        assert physics.last_step_profile.arbiter_count == 0
        assert not area.has_overlapping_bodies()
    finally:
        physics.clear_statics()
        physics.destroy()


def test_body_sensor_signal_and_raynodes_dirty_parent() -> None:
    physics = _make_physics()
    try:
        scene = SceneUnit(name="BodySensorScene")
        n1 = NodeUnit(name="B1")
        b1 = n1.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        b1.gravity_scale = 0.0
        b1.add_shape(BoxShape(width=60.0, height=60.0, friction=0.0, is_sensor=True))
        hits: list[object] = []
        b1.on_collision_enter.connect(lambda info: hits.append(info))

        n2 = NodeUnit(name="B2")
        b2 = n2.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        b2.gravity_scale = 0.0
        b2.add_shape(CircleShape(radius=15.0, friction=0.0))
        scene.root.attach(n1)
        scene.root.attach(n2)
        b1.on_start()
        b2.on_start()
        physics.step(1.0 / 60.0)
        assert len(hits) >= 1
    finally:
        physics.destroy()

    physics = _make_physics()
    try:
        physics.add_static(StaticBody(position=(200.0, 0.0), shapes=[BoxShape(width=20.0, height=120.0, friction=0.0)]))
        scene = SceneUnit(name="DirtyParentRay")
        parent = NodeUnit(name="Parent")
        ray = RayCast2D(name="Ray", target_position=(80.0, 0.0))
        scast = ShapeCast2D(
            name="SCast",
            shape=CircleShape(radius=8.0, friction=0.0),
            target_position=(80.0, 0.0),
        )
        parent.attach(ray)
        parent.attach(scast)
        scene.root.attach(parent)
        ray.on_ready()
        scast.on_ready()
        assert not ray.is_colliding()
        parent.transform.set_position(150.0, 0.0)
        ray.force_raycast_update()
        scast.force_shapecast_update()
        assert ray.is_colliding()
        assert scast.is_colliding()
    finally:
        physics.clear_statics()
        physics.destroy()
