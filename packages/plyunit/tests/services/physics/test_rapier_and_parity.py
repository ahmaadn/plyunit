"""Comprehensive physics conformance & regression tests (Rust + Rapier2D)."""

from __future__ import annotations

import importlib
from collections.abc import Generator

import pytest

from plyunit.core.schema_config import (
    AppConfig,
    GraphicsConfig,
    PhysicsConfig,
)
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
    CombineRule,
    Physics,
    PhysicsArea,
    PhysicsBody,
    PolygonShape,
    SegmentShape,
    StaticBody,
)


def _make_physics() -> Physics:
    if not has_physics():
        pytest.skip("plyunit._native built without --rapier")
    return Physics(
        gravity=(0.0, 900.0),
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
    monkeypatch.setattr(
        importlib.import_module("plyunit.core.units.unit"), "units", registry
    )
    return registry


@pytest.fixture()
def physics() -> Generator[Physics]:
    svc = _make_physics()
    yield svc
    svc.destroy()


def test_dynamic_fall_and_static_collision(physics: Physics) -> None:
    floor = StaticBody(
        position=(0.0, 200.0),
        shapes=[BoxShape(width=400.0, height=20.0, friction=0.8)],
    )
    physics.add_static(floor)
    assert physics.static_count == 1

    handle = physics.create_body(
        position=(0.0, 0.0),
        body_type=BodyType.DYNAMIC,
        shapes=[BoxShape(width=20.0, height=20.0, friction=0.5)],
        mass=1.0,
        gravity_scale=1.0,
    )
    assert physics.body_count == 1

    for _ in range(90):
        physics.step(1.0 / 60.0)

    pos = physics.get_position(handle)
    assert pos is not None
    assert 150.0 < pos[1] < 205.0

    physics.destroy_body(handle)
    assert physics.body_count == 0
    physics.clear_statics()
    assert physics.static_count == 0


def test_shapes_and_queries_parity(physics: Physics) -> None:
    box_static = StaticBody(
        position=(100.0, 0.0),
        shapes=[
            BoxShape(width=40.0, height=40.0, friction=0.5),
            CircleShape(radius=10.0, offset=(60.0, 0.0), friction=0.5),
            SegmentShape(a=(-20.0, 40.0), b=(20.0, 40.0), radius=2.0, friction=0.5),
            PolygonShape(
                vertices=[(-10.0, -40.0), (10.0, -40.0), (0.0, -60.0)],
                friction=0.5,
            ),
        ],
    )
    physics.add_static(box_static)

    # Point query
    pt_hits = physics.point_query(100.0, 0.0, max_distance=1.0)
    assert box_static in pt_hits

    # Ray cast
    ray_hits = physics.ray_cast((0.0, 0.0), (200.0, 0.0))
    assert len(ray_hits) >= 1
    obj, alpha, normal = ray_hits[0]
    assert obj is box_static
    assert 0.3 < alpha < 0.5
    assert normal[0] < -0.5

    # Area query & fast AABB query
    area_hits = physics.area_query(AABB(70.0, -30.0, 130.0, 30.0))
    assert box_static in area_hits
    fast_hits = physics.query_aabb_fast(AABB(70.0, -30.0, 130.0, 30.0))
    assert box_static in fast_hits

    # Shape cast (Circle & Box)
    c_hits = physics.shape_cast(
        CircleShape(radius=10.0, friction=0.0), (0.0, 0.0), (200.0, 0.0)
    )
    assert len(c_hits) >= 1
    assert c_hits[0].collider is box_static
    assert 0.25 < c_hits[0].fraction < 0.45

    b_hits = physics.shape_cast(
        BoxShape(width=20.0, height=20.0, friction=0.0), (0.0, 0.0), (200.0, 0.0)
    )
    assert len(b_hits) >= 1
    assert b_hits[0].collider is box_static


def test_raycast2d_and_shapecast2d_multiple_on_same_parent(physics: Physics) -> None:
    floor = StaticBody(
        position=(0.0, 100.0),
        shapes=[BoxShape(width=400.0, height=20.0, friction=0.5)],
    )
    physics.add_static(floor)

    scene = SceneUnit(name="TestScene")
    player = NodeUnit(name="Player")
    player.transform.set_position(0.0, 50.0)
    pbody = player.add_component(PhysicsBody(body_type=BodyType.KINEMATIC))
    pbody.add_shape(BoxShape(width=20.0, height=20.0, friction=0.0))

    # Attach TWO RayCast2D nodes and ONE ShapeCast2D node to the same parent
    left_ray = RayCast2D(name="LeftRay", target_position=(0.0, 80.0))
    left_ray.transform.set_position(-10.0, 0.0)
    right_ray = RayCast2D(name="RightRay", target_position=(0.0, 80.0))
    right_ray.transform.set_position(10.0, 0.0)
    ground_cast = ShapeCast2D(
        name="GroundCast",
        shape=BoxShape(width=20.0, height=6.0, friction=0.0),
        target_position=(0.0, 80.0),
    )
    player.attach(left_ray)
    player.attach(right_ray)
    player.attach(ground_cast)
    scene.root.attach(player)
    pbody.on_start()
    left_ray.on_ready()
    right_ray.on_ready()
    ground_cast.on_ready()

    assert left_ray.is_colliding()
    assert left_ray.get_collider() is floor
    assert right_ray.is_colliding()
    assert right_ray.get_collider() is floor
    assert ground_cast.is_colliding()
    assert ground_cast.get_collider(0) is floor


def test_kinematic_move_and_slide_and_floor_detection(physics: Physics) -> None:
    floor = StaticBody(
        position=(0.0, 100.0),
        shapes=[BoxShape(width=400.0, height=20.0, friction=0.5)],
    )
    physics.add_static(floor)

    scene = SceneUnit(name="SlideScene")
    player = NodeUnit(name="Player")
    player.transform.set_position(0.0, 60.0)
    body = player.add_component(PhysicsBody(body_type=BodyType.KINEMATIC))
    body.add_shape(BoxShape(width=20.0, height=20.0, friction=0.0))
    scene.root.attach(player)
    body.on_start()

    vel = body.move_and_slide((120.0, 300.0), 0.2, up_direction=(0.0, -1.0))
    assert body.is_on_floor()
    assert not body.is_on_ceiling()
    assert abs(vel[1]) < 1e-3
    assert player.transform.world.position[0] > 0.0
    assert player.transform.world.position[1] < 90.0


def test_area_overlap_and_joints_parity(physics: Physics) -> None:
    entered: list[object] = []
    exited: list[object] = []

    scene = SceneUnit(name="AreaScene")
    zone_node = NodeUnit(name="Zone")
    zone_node.transform.set_position(0.0, 50.0)
    area = zone_node.add_component(PhysicsArea(name="Zone"))
    area.add_shape(BoxShape(width=60.0, height=60.0, friction=0.0))
    area.on_body_entered.connect(lambda b: entered.append(b))
    area.on_body_exited.connect(lambda b: exited.append(b))

    ball_node = NodeUnit(name="Ball")
    ball_node.transform.set_position(0.0, 0.0)
    ball = ball_node.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
    ball.add_shape(CircleShape(radius=10.0, friction=0.2))

    scene.root.attach(zone_node)
    scene.root.attach(ball_node)
    area.on_start()
    ball.on_start()

    for _ in range(30):
        physics.step(1.0 / 60.0)

    assert ball in entered

    # Basic pin & distance joints
    h2 = physics.create_body(
        position=(40.0, 0.0),
        body_type=BodyType.DYNAMIC,
        shapes=[CircleShape(radius=10.0, friction=0.2)],
        mass=1.0,
        gravity_scale=1.0,
    )
    pin = physics.add_pin_joint(ball, h2)
    dist = physics.add_distance_joint(ball, h2, rest_length=40.0, stiffness=100.0, damping=5.0)
    physics.step(1.0 / 60.0)
    physics.remove_joint(pin)
    physics.remove_joint(dist)


def test_physics_config_validation() -> None:
    cfg = PhysicsConfig(gravity=(0.0, 900.0))
    cfg.validate()

    app_cfg = AppConfig.from_dict(
        {
            "title": "Test",
            "window_width": 800,
            "window_height": 600,
            "assets_path": "./data",
            "target_fps": 60,
            "fixed_update_hz": 60,
            "max_frame_delta_time": 0.25,
            "max_substeps_per_frame": 4,
            "log_level": "INFO",
            "graphics": GraphicsConfig(
                display_mode="windowed",
                scale_mode="letterbox",
                vsync=False,
                resizable=False,
                letterbox_color=(0, 0, 0, 255),
                map_mouse=False,
            ),
            "physics": {
                "gravity": (0.0, 900.0),
            },
        }
    )
    assert isinstance(app_cfg.physics, PhysicsConfig)
    assert app_cfg.physics.length_unit == 100.0
    assert app_cfg.physics.iterations == 4


def test_angle_wraparound_interpolation_no_flip(physics: Physics) -> None:
    """Crossing ±180 deg must not cause a 360-deg interpolation flip."""
    physics.set_gravity(0.0, 0.0)
    handle = physics.create_body(
        position=(0.0, 0.0),
        rotation=179.5,
        body_type=BodyType.DYNAMIC,
        shapes=[BoxShape(width=20.0, height=40.0, friction=0.5)],
        mass=1.0,
        gravity_scale=0.0,
    )
    physics.set_angular_velocity(handle, 60.0)  # +1 deg per 1/60s step -> crosses 180
    physics.step(1.0 / 60.0)

    records = [r for r in physics.iter_body_states() if r.handle == handle]
    assert len(records) == 1
    _, _, mid_angle = records[0].interpolated(0.5)
    # Must stay near 180 deg (179..181), never flip to ~0 or ±90 deg
    wrapped_dist = abs(((mid_angle - 180.0 + 180.0) % 360.0) - 180.0)
    assert wrapped_dist < 5.0, f"Unexpected wraparound flip: mid_angle={mid_angle}"


def test_one_sided_mask_zero_collision_parity(physics: Physics) -> None:
    """Godot/plyunit OR-filter: platform with mask=0 still blocks bodies masking its layer."""
    platform_filter = CollisionFilter(layer=1 << 0, mask=0)
    box_filter = CollisionFilter(layer=1 << 1, mask=(1 << 0) | (1 << 1))

    physics.create_body(
        position=(0.0, 100.0),
        body_type=BodyType.KINEMATIC,
        shapes=[BoxShape(width=200.0, height=20.0, friction=0.8)],
        mass=1.0,
        filter=platform_filter,
        gravity_scale=0.0,
    )
    box = physics.create_body(
        position=(0.0, 40.0),
        body_type=BodyType.DYNAMIC,
        shapes=[BoxShape(width=24.0, height=24.0, friction=0.6)],
        mass=1.0,
        filter=box_filter,
        gravity_scale=1.0,
    )

    for _ in range(90):
        physics.step(1.0 / 60.0)

    pos = physics.get_position(box)
    assert pos is not None
    # Box must rest on top of the kinematic platform (~y=78), not fall through
    assert 60.0 < pos[1] < 95.0, f"Box passed through platform: y={pos[1]}"


def test_ramp_slide_friction_combine_parity(physics: Physics) -> None:
    """Explicit CombineRule.MULTIPLY (0.6*0.4=0.24 < 0.25) slides; default AVERAGE (0.50) grips."""
    ramp = StaticBody(
        position=(0.0, 0.0),
        shapes=[
            SegmentShape(
                a=(0.0, 100.0),
                b=(400.0, 200.0),
                radius=3.0,
                friction=0.4,
                elasticity=0.0,
                friction_combine=CombineRule.MULTIPLY,
            )
        ],
    )
    physics.add_static(ramp)
    box = physics.create_body(
        position=(100.0, 80.0),
        body_type=BodyType.DYNAMIC,
        shapes=[
            BoxShape(
                width=24.0,
                height=24.0,
                friction=0.6,
                elasticity=0.0,
                friction_combine=CombineRule.MULTIPLY,
            )
        ],
        mass=1.0,
        gravity_scale=1.0,
    )

    for _ in range(120):
        physics.step(1.0 / 60.0)

    pos = physics.get_position(box)
    assert pos is not None
    assert pos[0] > 115.0, f"Box failed to slide down ramp: x={pos[0]}"


def test_move_and_slide_jump_when_touching_floor_no_freeze(physics: Physics) -> None:
    """Jumping upward while touching the floor at dist=0 must never freeze the body."""
    floor = StaticBody(
        position=(0.0, 110.0),
        shapes=[BoxShape(width=400.0, height=20.0, friction=0.8)],
    )
    physics.add_static(floor)

    scene = SceneUnit(name="JumpScene")
    player = NodeUnit(name="Player")
    # Floor top is y=100; player height=40 -> y=80 is exact flush contact (dist=0)
    player.transform.set_position(0.0, 80.0)
    body = player.add_component(PhysicsBody(body_type=BodyType.KINEMATIC))
    body.add_shape(BoxShape(width=28.0, height=40.0, friction=0.0))
    scene.root.attach(player)
    body.on_start()

    vx, vy = body.move_and_slide((200.0, -520.0), 1.0 / 60.0, up_direction=(0.0, -1.0))
    assert player.transform.world.position[1] < 75.0, (
        f"Player froze on jump: y={player.transform.world.position[1]}"
    )
    assert player.transform.world.position[0] > 1.0
    assert vy < -400.0
    assert vx > 100.0


# ---------------------------------------------------------------------------
# Comprehensive Physics Conformance Suite (Rapier & Pymunk Parity)
# ---------------------------------------------------------------------------


def test_free_fall_kinematics_accuracy(physics: Physics) -> None:
    """y(t) ≈ y0 + 0.5 * g * t^2 under constant gravity g=900."""
    physics.set_gravity(0.0, 900.0)
    h = physics.create_body(
        position=(0.0, 0.0),
        body_type=BodyType.DYNAMIC,
        shapes=[CircleShape(radius=10.0, friction=0.0)],
        mass=1.0,
        linear_damping=0.0,
        gravity_scale=1.0,
    )
    dt = 1.0 / 60.0
    steps = 30  # 0.5 s
    for _ in range(steps):
        physics.step(dt)
    pos = physics.get_position(h)
    vel = physics.get_velocity(h)
    assert pos is not None
    expected_y = 0.5 * 900.0 * (steps * dt) ** 2  # 112.5
    expected_vy = 900.0 * (steps * dt)  # 450.0
    assert abs(pos[1] - expected_y) < 12.0, f"y={pos[1]}, expected~{expected_y}"
    assert abs(vel[1] - expected_vy) < 25.0, f"vy={vel[1]}, expected~{expected_vy}"


def test_gravity_scale_and_fixed_rotation_parity(physics: Physics) -> None:
    physics.set_gravity(0.0, 900.0)
    zero_g = physics.create_body(
        position=(0.0, 0.0),
        body_type=BodyType.DYNAMIC,
        shapes=[BoxShape(width=20.0, height=20.0, friction=0.5)],
        mass=1.0,
        gravity_scale=0.0,
    )
    double_g = physics.create_body(
        position=(60.0, 0.0),
        body_type=BodyType.DYNAMIC,
        shapes=[BoxShape(width=20.0, height=20.0, friction=0.5)],
        mass=1.0,
        gravity_scale=2.0,
    )
    normal_g = physics.create_body(
        position=(120.0, 0.0),
        body_type=BodyType.DYNAMIC,
        shapes=[BoxShape(width=20.0, height=20.0, friction=0.5)],
        mass=1.0,
        gravity_scale=1.0,
        fixed_rotation=True,
    )
    physics.apply_impulse_at_point(normal_g, 50.0, 0.0, 120.0, -10.0)

    for _ in range(30):
        physics.step(1.0 / 60.0)

    p0 = physics.get_position(zero_g)
    p2 = physics.get_position(double_g)
    p1 = physics.get_position(normal_g)
    r1 = physics.get_rotation(normal_g)
    assert p0 is not None and p2 is not None and p1 is not None and r1 is not None
    assert abs(p0[1]) < 1.0
    assert p2[1] > p1[1] * 1.8
    assert abs(r1) < 1e-3, f"fixed_rotation body rotated: {r1}"


def test_impulse_and_linear_damping_parity(physics: Physics) -> None:
    physics.set_gravity(0.0, 0.0)
    mass = 2.0
    h = physics.create_body(
        position=(0.0, 0.0),
        body_type=BodyType.DYNAMIC,
        shapes=[CircleShape(radius=10.0, friction=0.0)],
        mass=mass,
        linear_damping=0.0,
        gravity_scale=0.0,
    )
    physics.apply_impulse(h, 200.0, 0.0)
    physics.step(1.0 / 60.0)
    vx, vy = physics.get_velocity(h)
    assert abs(vx - 100.0) < 5.0, f"Expected vx~100 (I/m), got {vx}"
    assert abs(vy) < 1e-3

    # Damped body must decelerate noticeably
    damped = physics.create_body(
        position=(0.0, 50.0),
        body_type=BodyType.DYNAMIC,
        shapes=[CircleShape(radius=10.0, friction=0.0)],
        mass=1.0,
        linear_damping=4.0,
        gravity_scale=0.0,
    )
    physics.set_velocity(damped, (200.0, 0.0))
    for _ in range(60):
        physics.step(1.0 / 60.0)
    dvx, _ = physics.get_velocity(damped)
    assert dvx < 50.0, f"Linear damping did not slow body: dvx={dvx}"


def test_sleep_and_wake_lifecycle(physics: Physics) -> None:
    h = physics.create_body(
        position=(0.0, 0.0),
        body_type=BodyType.DYNAMIC,
        shapes=[CircleShape(radius=10.0, friction=0.5)],
        mass=1.0,
        gravity_scale=1.0,
    )
    physics.sleep_body(h)
    assert physics.is_body_sleeping(h)
    physics.wake_body(h)
    assert not physics.is_body_sleeping(h)


def test_collision_group_and_mismatch_filter_parity(physics: Physics) -> None:
    physics.set_gravity(0.0, 900.0)
    # Two bodies sharing non-zero group must pass through each other
    same_group = CollisionFilter(layer=1, mask=1, group=7)
    floor_g = StaticBody(
        position=(0.0, 100.0),
        shapes=[BoxShape(width=200.0, height=20.0, friction=0.8)],
        filter=same_group,
    )
    physics.add_static(floor_g)
    ghost = physics.create_body(
        position=(0.0, 50.0),
        body_type=BodyType.DYNAMIC,
        shapes=[BoxShape(width=20.0, height=20.0, friction=0.5)],
        mass=1.0,
        filter=same_group,
        gravity_scale=1.0,
    )

    # Disjoint layer/mask must also pass through each other
    floor_d = StaticBody(
        position=(300.0, 100.0),
        shapes=[BoxShape(width=200.0, height=20.0, friction=0.8)],
        filter=CollisionFilter(layer=1 << 2, mask=0),
    )
    physics.add_static(floor_d)
    phantom = physics.create_body(
        position=(300.0, 50.0),
        body_type=BodyType.DYNAMIC,
        shapes=[BoxShape(width=20.0, height=20.0, friction=0.5)],
        mass=1.0,
        filter=CollisionFilter(layer=1 << 3, mask=0),
        gravity_scale=1.0,
    )

    for _ in range(45):
        physics.step(1.0 / 60.0)

    pg = physics.get_position(ghost)
    pp = physics.get_position(phantom)
    assert pg is not None and pp is not None
    assert pg[1] > 140.0, f"Same-group body should pass through: y={pg[1]}"
    assert pp[1] > 140.0, f"Disjoint-filter body should pass through: y={pp[1]}"


def test_collision_enter_and_exit_events(physics: Physics) -> None:
    entered: list[object] = []
    exited: list[object] = []

    floor = StaticBody(
        position=(0.0, 80.0),
        shapes=[BoxShape(width=200.0, height=20.0, friction=0.5)],
    )
    physics.add_static(floor)

    scene = SceneUnit(name="ColEventScene")
    node = NodeUnit(name="Ball")
    node.transform.set_position(0.0, 40.0)
    body = node.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
    body.add_shape(CircleShape(radius=10.0, friction=0.3))
    body.on_collision_enter.connect(lambda info: entered.append(info))
    body.on_collision_exit.connect(lambda other: exited.append(other))
    scene.root.attach(node)
    body.on_start()

    for _ in range(30):
        physics.step(1.0 / 60.0)
    assert len(entered) == 1

    # Teleport away so exit fires
    assert body._physics_handle is not None
    physics.set_body_state(body._physics_handle, position=(0.0, -200.0), velocity=(0.0, 0.0))
    physics.step(1.0 / 60.0)
    assert len(exited) == 1


def test_spatial_queries_filter_and_exclude(physics: Physics) -> None:
    f_a = CollisionFilter(layer=1 << 0, mask=0xFFFFFFFF)
    f_b = CollisionFilter(layer=1 << 1, mask=0xFFFFFFFF)
    st_a = StaticBody(
        position=(50.0, 0.0),
        shapes=[BoxShape(width=20.0, height=20.0, friction=0.5)],
        filter=f_a,
    )
    st_b = StaticBody(
        position=(100.0, 0.0),
        shapes=[BoxShape(width=20.0, height=20.0, friction=0.5)],
        filter=f_b,
    )
    physics.add_static(st_a)
    physics.add_static(st_b)

    # Filter only layer 1 (st_b); layer=0 ensures OR-semantics checks only q_filter.mask
    q_filter = CollisionFilter(layer=0, mask=1 << 1)
    assert st_a not in physics.point_query(50.0, 0.0, max_distance=1.0, filter=q_filter)
    assert st_b in physics.point_query(100.0, 0.0, max_distance=1.0, filter=q_filter)

    ray_hits = physics.ray_cast((0.0, 0.0), (150.0, 0.0), filter=q_filter)
    assert len(ray_hits) == 1 and ray_hits[0][0] is st_b

    # Empty area query returns empty list
    assert physics.area_query(AABB(500.0, 500.0, 600.0, 600.0)) == []

    # Shape cast exclude skips the excluded body handle
    self_body = physics.create_body(
        position=(20.0, 0.0),
        body_type=BodyType.KINEMATIC,
        shapes=[BoxShape(width=10.0, height=10.0, friction=0.0)],
        mass=1.0,
        gravity_scale=0.0,
    )
    hits_ex = physics.shape_cast(
        CircleShape(radius=4.0, friction=0.0),
        (20.0, 0.0),
        (80.0, 0.0),
        exclude=self_body,
    )
    assert all(h.collider is st_a for h in hits_ex)


def test_shape_sync_updates_queries(physics: Physics) -> None:
    scene = SceneUnit(name="SyncScene")
    node = NodeUnit(name="Grower")
    node.transform.set_position(0.0, 0.0)
    body = node.add_component(PhysicsBody(body_type=BodyType.KINEMATIC))
    body.add_shape(CircleShape(radius=5.0, friction=0.0))
    scene.root.attach(node)
    body.on_start()

    assert body not in physics.point_query(25.0, 0.0, max_distance=0.0)
    body.clear_shapes()
    body.add_shape(CircleShape(radius=40.0, friction=0.0))
    physics.sync_body_shapes(body)
    assert body in physics.point_query(25.0, 0.0, max_distance=0.0)


def test_zero_and_negative_dt_noop(physics: Physics) -> None:
    h = physics.create_body(
        position=(10.0, 20.0),
        body_type=BodyType.DYNAMIC,
        shapes=[CircleShape(radius=10.0, friction=0.0)],
        mass=1.0,
        gravity_scale=1.0,
    )
    physics.step(0.0)
    physics.step(-0.016)
    pos = physics.get_position(h)
    assert pos is not None
    assert abs(pos[0] - 10.0) < 1e-3 and abs(pos[1] - 20.0) < 1e-3


def test_collinear_polygon_raises_value_error() -> None:
    svc = _make_physics()
    with pytest.raises(ValueError):
        svc.add_static(
            StaticBody(
                position=(0.0, 0.0),
                shapes=[
                    PolygonShape(
                        vertices=[(0.0, 0.0), (10.0, 0.0), (20.0, 0.0)],
                        friction=0.5,
                    )
                ],
            )
        )
    svc.destroy()


def test_rapier_nan_inf_rejected() -> None:
    svc = _make_physics()
    h = svc.create_body(
        position=(0.0, 0.0),
        body_type=BodyType.DYNAMIC,
        shapes=[BoxShape(width=20.0, height=20.0, friction=0.5)],
        mass=1.0,
    )
    with pytest.raises(ValueError):
        svc.set_body_state(h, position=(float("nan"), 0.0))
    with pytest.raises(ValueError):
        svc.set_body_state(h, position=(0.0, float("inf")))
    with pytest.raises(ValueError):
        svc.set_body_state(h, rotation=float("nan"))
    with pytest.raises(ValueError):
        svc.set_velocity(h, (float("inf"), 0.0))
    with pytest.raises(ValueError):
        svc.set_angular_velocity(h, float("nan"))
    svc.destroy()


def test_rapier_remove_and_clear_statics_prune_active_pairs() -> None:
    svc = _make_physics()
    st1 = StaticBody(
        position=(0.0, 100.0),
        shapes=[BoxShape(width=200.0, height=20.0, friction=0.5)],
    )
    st2 = StaticBody(
        position=(300.0, 100.0),
        shapes=[BoxShape(width=200.0, height=20.0, friction=0.5)],
    )
    svc.add_static(st1)
    svc.add_static(st2)
    b1 = svc.create_body(
        position=(0.0, 60.0),
        body_type=BodyType.DYNAMIC,
        shapes=[BoxShape(width=20.0, height=20.0, friction=0.5)],
    )
    b2 = svc.create_body(
        position=(300.0, 60.0),
        body_type=BodyType.DYNAMIC,
        shapes=[BoxShape(width=20.0, height=20.0, friction=0.5)],
    )
    for _ in range(40):
        svc.step(1.0 / 60.0)
    assert len(svc._active_collisions) >= 2

    svc.remove_static(st1.id)
    svc.step(1.0 / 60.0)
    # Only b2 <-> st2 should remain
    assert len(svc._active_collisions) == 1

    svc.clear_statics()
    assert len(svc._active_collisions) == 0
    assert len(svc._collision_keys_by_handle) == 0

    svc.destroy_body_batch([b1, b2])
    assert len(svc._active_collisions) == 0
    assert len(svc._active_overlaps) == 0
    assert len(svc._collision_keys_by_handle) == 0
    assert len(svc._overlap_keys_by_handle) == 0
    svc.destroy()


def test_rapier_destroy_inside_sensor_callback_reentrant() -> None:
    svc = _make_physics()
    scene = SceneUnit(name="ReentrantKill")
    zone_node = NodeUnit(name="KillZone")
    zone_node.transform.set_position(0.0, 100.0)
    area = zone_node.add_component(PhysicsArea(name="KillZone"))
    area.add_shape(BoxShape(width=200.0, height=40.0, friction=0.0))
    killed = 0

    def on_enter(b: PhysicsBody) -> None:
        nonlocal killed
        svc.unregister_body(b)
        killed += 1

    area.on_body_entered.connect(on_enter)
    scene.root.attach(zone_node)
    area.on_start()

    for i in range(12):
        n = NodeUnit(name=f"V{i}")
        n.transform.set_position(-60.0 + i * 10.0, 60.0)
        body = n.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        body.add_shape(CircleShape(radius=8.0, friction=0.2))
        scene.root.attach(n)
        body.on_start()

    for _ in range(45):
        svc.step(1.0 / 60.0)

    assert killed == 12
    assert svc.body_count == 0
    assert len(svc._active_overlaps) == 0
    assert len(svc._overlap_keys_by_handle) == 0
    svc.destroy()


# ---------------------------------------------------------------------------
# Audit & Suite Regression Tests (2026-12 fixes)
# ---------------------------------------------------------------------------


def test_combine_rules_average_default_and_overrides(physics: Physics) -> None:
    """Default combine rule is AVERAGE; explicit MULTIPLY yields zero bounce on e=0 floor."""
    physics.add_static(
        StaticBody(
            position=(0.0, 200.0),
            shapes=[BoxShape(width=200.0, height=20.0, friction=0.0, elasticity=0.0)],
        )
    )
    ball_avg = physics.create_body(
        position=(-40.0, 40.0),
        body_type=BodyType.DYNAMIC,
        shapes=[CircleShape(radius=12.0, friction=0.0, elasticity=1.0)],
        mass=1.0,
    )
    ball_mul = physics.create_body(
        position=(40.0, 40.0),
        body_type=BodyType.DYNAMIC,
        shapes=[
            CircleShape(
                radius=12.0,
                friction=0.0,
                elasticity=1.0,
                elasticity_combine=CombineRule.MULTIPLY,
            )
        ],
        mass=1.0,
    )
    floor_top = 178.0
    min_avg = floor_top
    min_mul = floor_top
    hit_avg = False
    hit_mul = False
    for _ in range(120):
        physics.step(1.0 / 60.0)
        pa = physics.get_position(ball_avg)
        pm = physics.get_position(ball_mul)
        if pa is not None:
            if pa[1] >= floor_top - 4.0:
                hit_avg = True
            if hit_avg:
                min_avg = min(min_avg, pa[1])
        if pm is not None:
            if pm[1] >= floor_top - 4.0:
                hit_mul = True
            if hit_mul:
                min_mul = min(min_mul, pm[1])
    assert floor_top - min_avg > 20.0
    assert floor_top - min_mul < 5.0


def test_filter_group_u16_validation_and_python_parity() -> None:
    from plyunit.services.physics import PhysicsValidationError

    with pytest.raises(PhysicsValidationError):
        CollisionFilter(layer=1, mask=1, group=-1)
    with pytest.raises(PhysicsValidationError):
        CollisionFilter(layer=1, mask=1, group=65536)
    a = CollisionFilter(layer=1, mask=1, group=5)
    b = CollisionFilter(layer=1, mask=1, group=5)
    c = CollisionFilter(layer=1, mask=1, group=6)
    assert not a.can_collide_with(b)
    assert a.can_collide_with(c)


def test_polygon_and_geometry_validation_no_panic(physics: Physics) -> None:
    from plyunit.services.physics import PhysicsValidationError

    bad_shapes = [
        CircleShape(radius=float("nan"), friction=0.0),
        BoxShape(width=20.0, height=20.0, radius=15.0, friction=0.0),
        BoxShape(width=-1.0, height=10.0, friction=0.0),
        SegmentShape(a=(0.0, 0.0), b=(0.0, 0.0), radius=2.0, friction=0.0),
        SegmentShape(a=(0.0, 0.0), b=(10.0, 0.0), radius=-1.0, friction=0.0),
        PolygonShape(vertices=[(0.0, 0.0), (0.0, 0.0), (0.0, 0.0)], friction=0.0),
        PolygonShape(
            vertices=[
                (0.0, 0.0),
                (40.0, 0.0),
                (40.0, 10.0),
                (10.0, 10.0),
                (10.0, 40.0),
                (0.0, 40.0),
            ],
            friction=0.0,
        ),
        PolygonShape(
            vertices=[(0.0, 0.0), (40.0, 40.0), (40.0, 0.0), (0.0, 40.0)],
            friction=0.0,
        ),
    ]
    for shp in bad_shapes:
        with pytest.raises(PhysicsValidationError):
            physics.create_body(
                position=(0.0, 0.0),
                body_type=BodyType.DYNAMIC,
                shapes=[shp],
                mass=1.0,
            )


def test_transform_store_swap_unbind_and_reparent_bindings(physics: Physics) -> None:
    scene = SceneUnit(name="SlotSafety")
    scene.load()
    a = NodeUnit(name="A")
    a.transform.set_position(0.0, 10.0)
    b = NodeUnit(name="B")
    b.transform.set_position(50.0, 50.0)
    c = NodeUnit(name="C")
    c.transform.set_position(100.0, 0.0)
    child = NodeUnit(name="Child")
    child.transform.set_position(0.0, 20.0)
    cb = c.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
    cb.add_shape(CircleShape(radius=10.0, friction=0.5))
    c.attach(child)
    scene.root.attach(a)
    scene.root.attach(b)
    scene.root.attach(c)
    scene.sync_hierarchy_and_world_transforms()
    scene._dispatch_update(0.0)

    # Destroy A (swap-with-last shifts C into slot 0)
    a.destroy()
    for _ in range(20):
        physics.step(1.0 / 60.0)
        scene.sync_hierarchy_and_world_transforms()

    phys_pos = physics.get_position(cb._physics_handle)  # type: ignore[arg-type]
    assert phys_pos is not None
    assert abs(b.transform.world.position[1] - 50.0) < 1e-3
    assert abs(c.transform.world.position[1] - phys_pos[1]) < 1e-2
    assert abs(child.transform.world.position[1] - (phys_pos[1] + 20.0)) < 1e-2


def test_replace_shapes_atomic_and_orphan_joint_cleanup(physics: Physics) -> None:
    scene = SceneUnit(name="AtomicSwap")
    n = NodeUnit(name="Actor")
    b = n.add_component(PhysicsBody(body_type=BodyType.KINEMATIC, mass=1.0))
    b.add_shape(BoxShape(width=40.0, height=40.0, friction=0.0))
    scene.root.attach(n)
    b.on_start()
    physics.step(1.0 / 60.0)

    b.shapes = [
        BoxShape(width=40.0, height=40.0, offset=(500.0, 0.0), friction=0.0),
        CircleShape(radius=0.0, friction=0.0),
    ]
    with pytest.raises(ValueError):
        physics.sync_body_shapes(b)
    physics.step(1.0 / 60.0)
    assert physics.point_query(0.0, 0.0)
    assert not physics.point_query(500.0, 0.0)

    other = physics.create_body(
        position=(60.0, 0.0),
        body_type=BodyType.DYNAMIC,
        shapes=[CircleShape(radius=8.0, friction=0.0)],
        mass=1.0,
    )
    physics.add_pin_joint(b, other)
    assert physics._world.joint_count() == 1  # type: ignore[attr-defined]
    physics.destroy_body(other)
    assert physics._world.joint_count() == 0  # type: ignore[attr-defined]


def test_distance_joint_strict_stiffness_and_rotated_auto_len(physics: Physics) -> None:
    physics.set_gravity(0.0, 0.0)
    a = physics.create_body(
        position=(0.0, 0.0),
        rotation=90.0,
        body_type=BodyType.KINEMATIC,
        shapes=[CircleShape(radius=8.0, friction=0.0)],
    )
    b = physics.create_body(
        position=(100.0, 0.0),
        body_type=BodyType.DYNAMIC,
        shapes=[CircleShape(radius=8.0, friction=0.0)],
        mass=1.0,
        gravity_scale=0.0,
    )
    with pytest.raises(ValueError):
        physics.add_distance_joint(a, b, stiffness=0.0)
    with pytest.raises(ValueError):
        physics.add_distance_joint(a, b, stiffness=-10.0)

    physics.add_distance_joint(a, b, anchor_a=(40.0, 0.0), stiffness=1000.0, damping=1.0)
    for _ in range(30):
        physics.step(1.0 / 60.0)
    pb = physics.get_position(b)
    assert pb is not None
    # True world anchor of A is (0, 40) -> initial distance hypot(100, 40) = 107.7
    assert abs(((pb[0] - 0.0) ** 2 + (pb[1] - 40.0) ** 2) ** 0.5 - 107.703) < 2.0


def test_area_query_exact_and_query_aabb_fast_zero_filter(physics: Physics) -> None:
    circle = StaticBody(
        position=(100.0, 100.0),
        shapes=[CircleShape(radius=50.0, friction=0.0)],
    )
    physics.add_static(circle)
    assert circle not in physics.area_query(AABB(140.0, 140.0, 155.0, 155.0))
    assert circle in physics.area_query(AABB(130.0, 90.0, 155.0, 110.0))

    zero_h = physics.create_body(
        position=(400.0, 100.0),
        body_type=BodyType.KINEMATIC,
        shapes=[BoxShape(width=20.0, height=20.0, friction=0.0)],
        filter=CollisionFilter(layer=0, mask=0, group=0),
    )
    physics.step(1.0 / 60.0)
    hits = physics.query_aabb_fast(AABB(380.0, 80.0, 420.0, 120.0))
    assert any(getattr(x, "handle", None) == zero_h for x in hits)


def test_config_strict_and_damping_bounds() -> None:
    from plyunit.services.physics import PhysicsValidationError

    with pytest.raises(PhysicsValidationError):
        PhysicsConfig(gravity=(float("nan"), 0.0)).validate()
    with pytest.raises(PhysicsValidationError):
        PhysicsConfig(gravity=(0.0, 900.0), damping=1.5).validate()
    with pytest.raises(PhysicsValidationError):
        PhysicsConfig(gravity=(0.0, 900.0), sleep_time_threshold=-1.0).validate()
    with pytest.raises(ValueError):
        AppConfig.from_dict(
            {
                "title": "Bad",
                "window_width": 800,
                "window_height": 600,
                "assets_path": "./data",
                "target_fps": 60,
                "fixed_update_hz": 60,
                "max_frame_delta_time": 0.25,
                "max_substeps_per_frame": 4,
                "log_level": "INFO",
                "graphics": GraphicsConfig(
                    display_mode="windowed",
                    scale_mode="letterbox",
                    vsync=False,
                    resizable=False,
                    letterbox_color=(0, 0, 0, 255),
                    map_mouse=False,
                ),
                "physics": {"gravity": (0.0, 900.0), "enable_spatial_hash": True},
            }
        )


def test_service_configuration_introspection_and_records(physics: Physics) -> None:
    from plyunit.services.physics import PhysicsValidationError

    physics.gravity = (0.0, 500.0)
    assert physics.gravity == pytest.approx((0.0, 500.0))

    physics.configure_space(iterations=6, damping=0.95)
    physics.set_sleeping(True, 0.25)
    physics.set_sleeping(False, 0.0)
    physics.install_one_way_handler()

    with pytest.raises(PhysicsValidationError):
        physics.set_iterations(0)
    with pytest.raises(PhysicsValidationError):
        physics.set_iterations(True)
    with pytest.raises(PhysicsValidationError):
        physics.set_sleeping(True, 0.0)

    h1 = physics.create_body(
        position=(10.0, 20.0),
        body_type=BodyType.DYNAMIC,
        shapes=[BoxShape(width=20.0, height=20.0, friction=0.5)],
        mass=2.0,
    )
    h2 = physics.create_body(
        position=(50.0, 20.0),
        body_type=BodyType.KINEMATIC,
        shapes=[CircleShape(radius=10.0, friction=0.5)],
    )
    static = StaticBody(
        position=(10.0, 100.0),
        shapes=[BoxShape(width=80.0, height=10.0, friction=0.5)],
    )
    physics.add_static(static)
    # Duplicate add_static is ignored.
    physics.add_static(static)
    assert physics.static_count == 1
    assert physics.get_statics() == [static]

    area = PhysicsArea(name="zone")
    area.add_shape(BoxShape(width=40.0, height=40.0, friction=0.0))
    scene = SceneUnit("cfg_scene")
    area_node = NodeUnit("area_node")
    area_node.add_component(area)
    scene.root.attach(area_node)
    physics.register_area(area)
    # Duplicate register_area is a no-op.
    physics.register_area(area)
    assert physics.area_count == 1
    assert physics.get_areas() == [area]

    physics.step(1.0 / 60.0)

    body_records = list(physics.iter_body_states())
    dyn_records = list(physics.iter_dynamic_states())
    area_records = list(physics.iter_area_states())
    assert len(body_records) == 2
    assert len(dyn_records) == 1
    assert len(area_records) == 1

    rec = dyn_records[0]
    assert isinstance(rec.is_sleeping, bool)
    assert len(list(rec.shape_bounds)) == 1
    assert len(rec.state()) == 3
    assert len(rec.interpolated(0.5)) == 3

    arec = area_records[0]
    assert len(list(arec.shape_bounds)) == 1
    assert len(arec.state()) == 3
    assert len(arec.interpolated(0.5)) == 3

    _ = list(physics.iter_contact_points())

    # Joint handle validation and removal.
    unregistered = PhysicsBody(name="unreg")
    with pytest.raises(ValueError):
        physics.add_pin_joint(unregistered, h1)
    jid = physics.add_pin_joint(h1, h2)
    physics.remove_joint(jid)

    physics.destroy_body_batch([h1, h2])
    assert physics.body_count == 0
    physics.unregister_area(area)
    assert physics.area_count == 0


def test_service_pause_resume_and_area_monitoring_sync(physics: Physics) -> None:
    scene = SceneUnit("sync_scene")
    parent = NodeUnit("parent")
    parent.transform.local.position = (10.0, 20.0)
    scene.root.attach(parent)

    body_node = NodeUnit("body_node")
    body = PhysicsBody(name="b", body_type=BodyType.DYNAMIC, mass=1.0)
    body.add_shape(CircleShape(radius=12.0, friction=0.5))
    body_node.add_component(body)
    parent.attach(body_node)
    physics.register_body(body)
    assert physics.get_bodies() == [body]

    area_node = NodeUnit("area_node")
    area = PhysicsArea(name="a")
    area.add_shape(CircleShape(radius=30.0, friction=0.0))
    area_node.add_component(area)
    parent.attach(area_node)
    area.on_start()

    # Pause & resume both body and area with dirty transforms.
    physics.pause_node_component(body)
    body_node.transform.local.position = (5.0, 5.0)
    body_node.transform.dirty = True
    physics.resume_node_component(body)

    physics.pause_node_component(area)
    area_node.transform.local.position = (5.0, 5.0)
    area_node.transform.dirty = True
    physics.resume_node_component(area)

    # Re-sync area monitoring while overlapping.
    entered: list[PhysicsBody] = []

    def _on_body_enter(other: PhysicsBody) -> None:
        entered.append(other)

    area.on_body_entered.connect(_on_body_enter)
    area.monitoring = False
    physics.step(1.0 / 60.0)
    assert entered == []
    area.monitoring = True
    assert body in area.get_overlapping_bodies()

    # Area shape sync & body unregister.
    area.add_shape(BoxShape(width=50.0, height=50.0, friction=0.0))
    physics.sync_area_shapes(area)
    physics.unregister_body(body)
    assert physics.body_count == 0
    # Unregistering twice is safe.
    physics.unregister_body(body)
    physics.unregister_area(area)
    physics.unregister_area(area)


def test_distance_joint_default_stiffness_parity(physics: Physics) -> None:
    ha = physics.create_body(
        position=(0.0, 0.0),
        body_type=BodyType.KINEMATIC,
        shapes=[CircleShape(radius=10.0, friction=0.0)],
        mass=1.0,
    )
    hb = physics.create_body(
        position=(40.0, 0.0),
        body_type=BodyType.DYNAMIC,
        shapes=[CircleShape(radius=10.0, friction=0.0)],
        mass=1.0,
    )
    jh = physics.add_distance_joint(ha, hb)
    physics.step(1.0 / 60.0)
    physics.remove_joint(jh)

