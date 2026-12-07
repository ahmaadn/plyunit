from __future__ import annotations

import pytest


def _make_physics(
    gravity: tuple[float, float] = (0.0, 0.0), enable_spatial_hash: bool = False
):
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
        enable_spatial_hash=enable_spatial_hash,
    )


def test_physics_service_static_and_query():
    pytest.importorskip("pymunk")
    import plyunit as pu

    svc = _make_physics(gravity=(0.0, 0.0), enable_spatial_hash=False)
    s = pu.StaticBody(
        position=(100.0, 100.0),
        shapes=[pu.BoxShape(width=40, height=20, friction=0.5)],
    )
    svc.add_static(s)
    svc.add_static_batch([
        pu.StaticBody(
            position=(200.0, 200.0),
            shapes=[pu.CircleShape(radius=10.0, friction=0.5)],
        )
    ])
    h = svc.create_body(
        position=(0.0, 0.0),
        shapes=[pu.CircleShape(radius=5.0, friction=0.5)],
        filter=pu.CollisionFilter(),
    )
    svc.step(1 / 60)
    state = svc.get_body_state(h)
    assert state is not None
    assert svc.body_count >= 1
    svc.remove_static(s.id)
    svc.destroy_body(h)


def test_physics_service_configure_and_step():
    pytest.importorskip("pymunk")
    import plyunit as pu

    svc = _make_physics(gravity=(0.0, 500.0), enable_spatial_hash=True)
    handles = []
    for i in range(3):
        h = svc.create_body(
            position=(i * 10.0, 0.0),
            shapes=[pu.CircleShape(radius=3.0, friction=0.5)],
            filter=pu.CollisionFilter(),
        )
        handles.append(h)
    svc.configure_space(iterations=4, damping=0.95)
    svc.step(0.016)
    for h in handles:
        svc.destroy_body(h)


def test_physics_area_register_via_service():
    pytest.importorskip("pymunk")
    import plyunit as pu
    from plyunit.backends.physics.pymunk.physics_area import PhysicsArea

    svc = _make_physics(gravity=(0.0, 0.0), enable_spatial_hash=False)
    registry = pu.UnitRegistry()
    registry.register(svc)
    node = pu.NodeUnit(name="area-node")
    node.global_units = registry
    node.units = registry
    area = node.add_component(PhysicsArea(name="z"))
    area.add_shape(pu.BoxShape(width=20, height=20, friction=0.5))
    area.on_start()
    assert area._physics_service is svc
    assert area._registered is True
    assert svc.area_count == 1
    area.on_destroy()
    assert svc.area_count == 0
