from __future__ import annotations

import pytest


def _make_physics(gravity: tuple[float, float] = (0.0, 0.0)):
    import plyunit as pu

    return pu.Physics(
        world_bounds=(-2000.0, -2000.0, 4000.0, 4000.0),
        gravity=gravity,
        spatial_hash_dim=100.0,
        spatial_hash_count=1000,
        sleep_time_threshold=0.5,
        idle_speed_threshold=5.0,
        iterations=10,
        damping=1.0,
        enable_spatial_hash=False,
    )


def test_set_gravity_and_destroy_batch():
    pytest.importorskip("pymunk")
    import plyunit as pu

    svc = _make_physics(gravity=(0.0, 100.0))
    svc.set_gravity(0.0, 500.0)
    handles = [
        svc.create_body(
            position=(float(i), 0.0),
            shapes=[pu.CircleShape(radius=3.0, friction=0.5)],
            filter=pu.CollisionFilter(),
        )
        for i in range(5)
    ]
    svc.destroy_body_batch(handles)
    assert svc.gravity == (0.0, 500.0)
    assert svc.body_count == 0


def test_register_unregister_area_and_step():
    pytest.importorskip("pymunk")
    import plyunit as pu
    from plyunit.backends.physics.pymunk.physics_area import PhysicsArea

    svc = _make_physics(gravity=(0.0, 0.0))
    registry = pu.UnitRegistry()
    registry.register(svc)

    node = pu.NodeUnit(name="area-node")
    node.global_units = registry
    node.units = registry
    node.transform.set_position(50, 50)
    node.transform.recalc_world(None)

    area = node.add_component(PhysicsArea(name="zone"))
    area.add_shape(pu.BoxShape(width=30, height=30, friction=0.5))
    area.add_shape(pu.CircleShape(radius=10, friction=0.5))
    area.on_start()
    assert area._registered is True
    assert area._physics_service is svc
    assert svc.area_count == 1

    # dynamic body that might overlap
    h = svc.create_body(
        position=(50.0, 50.0),
        shapes=[pu.CircleShape(radius=5.0, friction=0.5)],
        filter=pu.CollisionFilter(),
    )
    for _ in range(3):
        svc.step(1 / 60)

    area.on_destroy()
    svc.destroy_body(h)


def test_kinematic_body_sync():
    pytest.importorskip("pymunk")
    import plyunit as pu
    from plyunit.services.physics._types import BodyType

    svc = _make_physics(gravity=(0.0, 0.0))
    registry = pu.UnitRegistry()
    registry.register(svc)
    node = pu.NodeUnit(name="kin")
    node.global_units = registry
    node.units = registry
    node.transform.set_position(0, 0)
    node.transform.recalc_world(None)
    node.transform.reset_interpolation()

    body = node.add_component(pu.PhysicsBody(body_type=BodyType.KINEMATIC))
    body.add_shape(pu.BoxShape(width=10, height=10, friction=0.5))
    body.on_start()
    node.transform.set_position(40, 0)
    node.transform.recalc_world(None)
    svc.step(1 / 30)
    svc.step(1 / 30)
    handle = body._physics_handle
    assert handle is not None
    assert svc.get_position(handle) == pytest.approx((40.0, 0.0))
    node.destroy_component(body)
    assert svc.body_count == 0


def test_static_segment_polygon_aabb():
    pytest.importorskip("pymunk")
    import plyunit as pu

    svc = _make_physics(gravity=(0.0, 0.0))
    s1 = pu.StaticBody(
        position=(0, 0),
        shapes=[pu.SegmentShape(a=(-50, 0), b=(50, 0), radius=2, friction=0.5)],
    )
    s2 = pu.StaticBody(
        position=(100, 100),
        shapes=[
            pu.PolygonShape(vertices=[(-10, -10), (10, -10), (0, 10)], friction=0.5)
        ],
    )
    svc.add_static(s1)
    svc.add_static(s2)
    svc.step(1 / 60)
    svc.remove_static(s1.id)
    svc.remove_static(s2.id)
