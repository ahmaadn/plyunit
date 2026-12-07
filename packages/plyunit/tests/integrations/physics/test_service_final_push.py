from __future__ import annotations

import pytest


def test_physics_many_operations():
    pytest.importorskip("pymunk")
    import plyunit as pu
    from plyunit.backends.physics.pymunk.physics_area import PhysicsArea
    from plyunit.services.physics._types import BodyType

    svc = pu.Physics(
        world_bounds=(-2000.0, -2000.0, 4000.0, 4000.0),
        gravity=(0.0, 200.0),
        spatial_hash_dim=100.0,
        spatial_hash_count=1000,
        sleep_time_threshold=0.5,
        idle_speed_threshold=5.0,
        iterations=6,
        damping=0.95,
        enable_spatial_hash=True,
    )
    svc.set_gravity(0.0, 300.0)
    svc.profile_enabled = True

    statics = []
    for i, shape in enumerate([
        pu.BoxShape(width=20, height=10, offset=(0, 0), friction=0.5),
        pu.CircleShape(radius=8, offset=(1, 1), friction=0.5),
        pu.SegmentShape(a=(-20, 0), b=(20, 0), radius=1, friction=0.5),
        pu.PolygonShape(vertices=[(-5, -5), (5, -5), (0, 5)], friction=0.5),
    ]):
        s = pu.StaticBody(position=(i * 40.0, 100.0), shapes=[shape])
        svc.add_static(s)
        statics.append(s)

    svc.add_static(statics[0])  # duplicate no-op

    reg = pu.UnitRegistry()
    reg.register(svc)

    nodes = []
    for i, btype in enumerate((BodyType.DYNAMIC, BodyType.KINEMATIC, BodyType.DYNAMIC)):
        n = pu.NodeUnit(name=f"n{i}")
        n.global_units = reg
        n.units = reg
        n.transform.set_position(float(i * 15), 0.0)
        n.transform.recalc_world(None)
        n.transform.reset_interpolation()
        body = n.add_component(pu.PhysicsBody(body_type=btype))
        body.add_shape(pu.CircleShape(radius=5, friction=0.5))
        body.add_shape(pu.BoxShape(width=6, height=6, friction=0.5))
        body.on_start()
        nodes.append((n, body))

    an = pu.NodeUnit(name="area")
    an.global_units = reg
    an.units = reg
    an.transform.set_position(0, 0)
    an.transform.recalc_world(None)
    area = an.add_component(PhysicsArea(name="a"))
    area.add_shape(pu.BoxShape(width=50, height=50, friction=0.5))
    area.add_shape(pu.CircleShape(radius=20, friction=0.5))
    area.on_start()

    handles = [
        svc.create_body(
            position=(i * 5.0, -20.0),
            shapes=[pu.CircleShape(radius=3, friction=0.5)],
            filter=pu.CollisionFilter(),
            mass=2.0,
            fixed_rotation=True,
            gravity_scale=0.5,
            linear_damping=0.1,
            angular_damping=0.1,
            user_data={"i": i},
        )
        for i in range(3)
    ]

    for _ in range(5):
        n, body = nodes[1]
        n.transform.set_position(n.transform.world.position[0] + 1, 0)
        n.transform.recalc_world(None)
        svc.step(1 / 60)

    assert svc.last_step_profile.shape_count == 15
    assert svc.body_count == 6
    assert svc.area_count == 1
    assert svc.static_count == 4

    svc.destroy_body_batch(handles)
    for n, body in nodes:
        n.destroy_component(body)
        assert body._registered is False
    an.destroy()
    assert area._registered is False
    for s in statics:
        svc.remove_static(s.id)
    svc.clear_statics()
    assert svc.body_count == svc.area_count == svc.static_count == 0
    assert list(svc.iter_body_states()) == []
    assert list(svc.iter_area_states()) == []
    assert len(svc._space.bodies) == len(svc._space.shapes) == 0
