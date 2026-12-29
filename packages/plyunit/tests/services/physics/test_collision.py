"""Collision verification tests migrated from examples/physics/."""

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
    CollisionFilter,
    CombineRule,
    Physics,
    PhysicsBody,
    PhysicsValidationError,
    PolygonShape,
    SegmentShape,
    StaticBody,
)


def _make_physics(
    *,
    gravity: tuple[float, float] = (0.0, 900.0),
    iterations: int = 4,
) -> Physics:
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


def _build_box_arena(
    physics: Physics,
    *,
    width: float = 1280.0,
    height: float = 720.0,
    margin: float = 40.0,
    wall_thickness: float = 40.0,
    friction: float = 0.6,
    elasticity: float = 0.0,
) -> None:
    floor_y = height - margin
    wall_h = height - margin * 2.0
    floor_w = width - margin * 2.0 + wall_thickness
    specs = (
        ((width * 0.5, floor_y + wall_thickness * 0.5), floor_w, wall_thickness),
        ((margin - wall_thickness * 0.5, height * 0.5), wall_thickness, wall_h + wall_thickness),
        (
            (width - margin + wall_thickness * 0.5, height * 0.5),
            wall_thickness,
            wall_h + wall_thickness,
        ),
    )
    for pos, w, h in specs:
        physics.add_static(
            StaticBody(
                position=pos,
                shapes=[BoxShape(width=w, height=h, friction=friction, elasticity=elasticity)],
            )
        )


@pytest.fixture(autouse=True)
def isolated_registry(monkeypatch: pytest.MonkeyPatch):
    from plyunit.core.units.unit_registry import UnitRegistry

    registry = UnitRegistry()
    monkeypatch.setattr(importlib.import_module("plyunit.core.units.unit"), "units", registry)
    return registry


def test_shapes_gallery_and_rounded_box_bounds() -> None:
    physics = _make_physics()
    try:
        _build_box_arena(physics, friction=0.7, elasticity=0.2)
        physics.add_static(
            StaticBody(
                position=(0.0, 0.0),
                shapes=[
                    SegmentShape(a=(160.0, 460.0), b=(480.0, 540.0), radius=4.0, friction=0.4),
                    SegmentShape(a=(1120.0, 450.0), b=(800.0, 530.0), radius=4.0, friction=0.4),
                ],
            )
        )
        handles = {
            "circle": physics.create_body(
                position=(210.0, 220.0),
                body_type=BodyType.DYNAMIC,
                shapes=[CircleShape(radius=18.0, friction=0.5, elasticity=0.25)],
                mass=1.0,
            ),
            "box": physics.create_body(
                position=(370.0, 220.0),
                rotation=12.0,
                body_type=BodyType.DYNAMIC,
                shapes=[BoxShape(width=34.0, height=28.0, friction=0.6, elasticity=0.1)],
                mass=1.0,
            ),
            "rounded_box": physics.create_body(
                position=(540.0, 220.0),
                body_type=BodyType.DYNAMIC,
                shapes=[BoxShape(width=36.0, height=36.0, radius=6.0, friction=0.5, elasticity=0.2)],
                mass=1.0,
            ),
            "segment": physics.create_body(
                position=(710.0, 220.0),
                rotation=25.0,
                body_type=BodyType.DYNAMIC,
                shapes=[SegmentShape(a=(-26.0, 0.0), b=(26.0, 0.0), radius=5.0, friction=0.5)],
                mass=1.0,
            ),
            "polygon": physics.create_body(
                position=(880.0, 220.0),
                body_type=BodyType.DYNAMIC,
                shapes=[
                    PolygonShape(
                        vertices=[(-22.0, 14.0), (22.0, 14.0), (14.0, -18.0), (-8.0, -22.0)],
                        friction=0.6,
                    )
                ],
                mass=1.2,
            ),
            "compound": physics.create_body(
                position=(1040.0, 220.0),
                body_type=BodyType.DYNAMIC,
                shapes=[
                    BoxShape(width=36.0, height=14.0, offset=(0.0, 0.0), friction=0.6),
                    CircleShape(radius=10.0, offset=(-18.0, 10.0), friction=0.5),
                    CircleShape(radius=10.0, offset=(18.0, 10.0), friction=0.5),
                ],
                mass=1.8,
            ),
        }
        for _ in range(180):
            physics.step(1.0 / 60.0)

        for kind, h in handles.items():
            pos = physics.get_position(h)
            assert _is_finite_pair(pos), f"{kind} produced non-finite pos: {pos}"
            assert pos is not None
            assert -40.0 <= pos[0] <= 1320.0 and pos[1] <= 760.0, f"{kind} escaped: {pos}"

        probe = physics.create_body(
            position=(640.0, 140.0),
            rotation=0.0,
            body_type=BodyType.KINEMATIC,
            shapes=[BoxShape(width=36.0, height=36.0, radius=6.0, friction=0.0)],
            mass=1.0,
        )
        physics.step(1.0 / 60.0)
        bounds = list(next(r for r in physics.iter_body_states() if r.handle == probe).shape_bounds)
        assert bounds
        assert max(abs(bounds[0].width - 36.0), abs(bounds[0].height - 36.0)) <= 1.0
    finally:
        physics.clear_statics()
        physics.destroy()


def test_restitution_and_friction_average_default_vs_multiply() -> None:
    physics = _make_physics()
    try:
        bounce_cases = [
            ("avg_1_0", 200.0, 1.0, 0.0, CombineRule.AVERAGE, 0.5),
            ("avg_1_05", 420.0, 1.0, 0.5, CombineRule.AVERAGE, 0.75),
            ("avg_08_08", 640.0, 0.8, 0.8, CombineRule.AVERAGE, 0.8),
            ("mul_1_0", 860.0, 1.0, 0.0, CombineRule.MULTIPLY, 0.0),
        ]
        handles = []
        for label, x, ball_e, floor_e, rule, eff in bounce_cases:
            physics.add_static(
                StaticBody(
                    position=(x, 520.0),
                    shapes=[
                        BoxShape(
                            width=170.0,
                            height=24.0,
                            friction=0.5,
                            elasticity=floor_e,
                            elasticity_combine=rule,
                        )
                    ],
                )
            )
            h = physics.create_body(
                position=(x, 180.0),
                body_type=BodyType.DYNAMIC,
                shapes=[
                    CircleShape(
                        radius=18.0,
                        friction=0.0,
                        elasticity=ball_e,
                        elasticity_combine=rule,
                    )
                ],
                mass=1.0,
            )
            handles.append((label, h, eff))

        slide_handles = {}
        for label, y, floor_f in (("zero", 590.0, 0.0), ("rough", 665.0, 0.9)):
            physics.add_static(
                StaticBody(
                    position=(640.0, y),
                    shapes=[BoxShape(width=1160.0, height=18.0, friction=floor_f, elasticity=0.0)],
                )
            )
            h = physics.create_body(
                position=(140.0, y - 24.0),
                body_type=BodyType.DYNAMIC,
                shapes=[BoxShape(width=28.0, height=28.0, friction=0.9, elasticity=0.0)],
                mass=1.0,
                fixed_rotation=True,
            )
            physics.set_velocity(h, (380.0, 0.0))
            slide_handles[label] = h

        floor_top = 520.0 - 12.0 - 18.0
        drop_h = floor_top - 180.0
        min_y = {label: floor_top for label, _, _ in handles}
        hit = {label: False for label, _, _ in handles}
        for _ in range(180):
            physics.step(1.0 / 60.0)
            for label, h, _ in handles:
                pos = physics.get_position(h)
                if pos is None:
                    continue
                if pos[1] >= floor_top - 4.0:
                    hit[label] = True
                if hit[label]:
                    min_y[label] = min(min_y[label], pos[1])

        for label, _h, eff in handles:
            ratio = max(0.0, floor_top - min_y[label]) / drop_h
            if eff == 0.0:
                assert ratio < 0.05, f"{label} bounced unexpectedly: {ratio}"
            else:
                assert ratio > 0.1, f"{label} failed to bounce: {ratio}"

        p_zero = physics.get_position(slide_handles["zero"])
        p_rough = physics.get_position(slide_handles["rough"])
        assert p_zero is not None and p_rough is not None
        dx_zero = p_zero[0] - 140.0
        dx_rough = p_rough[0] - 140.0
        assert dx_zero < dx_rough * 3.0 and dx_zero < 600.0
    finally:
        physics.clear_statics()
        physics.destroy()


@pytest.mark.parametrize("levels", [5, 10, 20, 40])
@pytest.mark.parametrize("iters", [4, 8])
def test_stacking_tower_stability(levels: int, iters: int) -> None:
    physics = _make_physics(iterations=iters)
    try:
        _build_box_arena(physics, friction=0.9)
        items = []
        box_w, box_h = 28.0, 16.0
        for row in range(levels):
            y = 680.0 - box_h * 0.5 - row * box_h
            h = physics.create_body(
                position=(640.0, y),
                body_type=BodyType.DYNAMIC,
                shapes=[BoxShape(width=box_w, height=box_h, friction=0.8, elasticity=0.0)],
                mass=1.0,
            )
            items.append((h, 640.0))
        for _ in range(180):
            physics.step(1.0 / 60.0)
        max_drift = 0.0
        for h, sx in items:
            pos = physics.get_position(h)
            assert _is_finite_pair(pos)
            assert pos is not None
            max_drift = max(max_drift, abs(pos[0] - sx))
        assert max_drift < 40.0, f"tower h={levels} it={iters} drifted {max_drift:.1f}px"
    finally:
        physics.clear_statics()
        physics.destroy()


def test_stacking_tower_single_iteration_remains_finite() -> None:
    physics = _make_physics(iterations=1)
    try:
        _build_box_arena(physics, friction=0.9)
        handles = []
        for row in range(40):
            y = 680.0 - 8.0 - row * 16.0
            handles.append(
                physics.create_body(
                    position=(640.0, y),
                    body_type=BodyType.DYNAMIC,
                    shapes=[BoxShape(width=28.0, height=16.0, friction=0.8)],
                    mass=1.0,
                )
            )
        for _ in range(180):
            physics.step(1.0 / 60.0)
        for h in handles:
            assert _is_finite_pair(physics.get_position(h))
    finally:
        physics.clear_statics()
        physics.destroy()


def test_stacking_pyramid_stability() -> None:
    physics = _make_physics(iterations=4)
    try:
        _build_box_arena(physics, friction=0.9)
        size = 20.0
        rows = 12
        items = []
        for r in range(rows):
            count = rows - r
            start_x = 640.0 - (count - 1) * (size + 1.0) * 0.5
            y = 680.0 - size * 0.5 - r * size
            for c in range(count):
                h = physics.create_body(
                    position=(start_x + c * (size + 1.0), y),
                    body_type=BodyType.DYNAMIC,
                    shapes=[BoxShape(width=size, height=size, friction=0.8)],
                    mass=1.0,
                )
                items.append((h, y))
        for _ in range(180):
            physics.step(1.0 / 60.0)
        max_y_drift = max(abs((physics.get_position(h) or (0.0, 0.0))[1] - sy) for h, sy in items)
        assert max_y_drift < 12.0
    finally:
        physics.clear_statics()
        physics.destroy()


@pytest.mark.parametrize(
    ("flt_a", "flt_b", "expected"),
    [
        (CollisionFilter(layer=1 << 1, mask=1 << 2, group=0), CollisionFilter(layer=1 << 2, mask=0, group=0), True),
        (
            CollisionFilter(layer=1 << 1, mask=1 << 1, group=0),
            CollisionFilter(layer=1 << 2, mask=1 << 2, group=0),
            False,
        ),
        (
            CollisionFilter(layer=1 << 31, mask=1 << 31, group=0),
            CollisionFilter(layer=1 << 31, mask=0, group=0),
            True,
        ),
        (CollisionFilter(layer=1, mask=1, group=1), CollisionFilter(layer=1, mask=1, group=1), False),
    ],
)
def test_collision_filter_matrix_parity(
    flt_a: CollisionFilter,
    flt_b: CollisionFilter,
    expected: bool,
) -> None:
    physics = _make_physics()
    try:
        physics.add_static(
            StaticBody(
                position=(0.0, 120.0),
                shapes=[BoxShape(width=200.0, height=20.0, friction=0.5)],
                filter=flt_b,
            )
        )
        h = physics.create_body(
            position=(0.0, 60.0),
            body_type=BodyType.DYNAMIC,
            shapes=[CircleShape(radius=14.0, friction=0.5)],
            mass=1.0,
            filter=flt_a,
        )
        for _ in range(45):
            physics.step(1.0 / 60.0)
        pos = physics.get_position(h)
        rust_collided = pos is not None and pos[1] < 130.0
        assert rust_collided is expected
        assert flt_a.can_collide_with(flt_b) is expected
    finally:
        physics.clear_statics()
        physics.destroy()


@pytest.mark.parametrize("bad_group", [65536, 65537, -1])
def test_collision_filter_group_bounds_rejected(bad_group: int) -> None:
    with pytest.raises(PhysicsValidationError):
        CollisionFilter(layer=1, mask=1, group=bad_group)


def test_one_way_platforms_matrix_and_raycast_opt_in() -> None:
    for install_handler in (False, True):
        physics = _make_physics(gravity=(0.0, 0.0))
        try:
            if install_handler:
                physics.install_one_way_handler()
            physics.add_static(
                StaticBody(
                    position=(0.0, 0.0),
                    shapes=[BoxShape(width=240.0, height=16.0, friction=0.5)],
                    user_data={"is_one_way": True},
                )
            )
            h = physics.create_body(
                position=(0.0, 60.0),
                body_type=BodyType.DYNAMIC,
                shapes=[CircleShape(radius=14.0, friction=0.0)],
                mass=1.0,
                gravity_scale=0.0,
            )
            physics.set_velocity(h, (0.0, -450.0))
            for _ in range(30):
                physics.step(1.0 / 60.0)
            pos = physics.get_position(h)
            assert pos is not None and pos[1] < -20.0
        finally:
            physics.clear_statics()
            physics.destroy()

    # Oblique upward pass-through and event suppression
    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        physics.add_static(
            StaticBody(
                position=(0.0, 0.0),
                shapes=[BoxShape(width=240.0, height=16.0, friction=0.5)],
                user_data={"is_one_way": True},
            )
        )
        scene = SceneUnit(name="OneWayEventScene")
        node = NodeUnit(name="Runner")
        node.transform.set_position(0.0, 60.0)
        body = node.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        body.gravity_scale = 0.0
        body.add_shape(CircleShape(radius=14.0, friction=0.0))
        enters = 0

        def _count(_info: object) -> None:
            nonlocal enters
            enters += 1

        body.on_collision_enter.connect(_count)
        scene.root.attach(node)
        body.on_start()
        body.velocity = (0.0, -400.0)
        for _ in range(30):
            physics.step(1.0 / 60.0)
        assert enters == 0

        ray_default = physics.ray_cast((0.0, 60.0), (0.0, -60.0))
        ray_excluded = physics.ray_cast((0.0, 60.0), (0.0, -60.0), exclude_one_way=True)
        assert len(ray_default) == 1
        assert len(ray_excluded) == 0
    finally:
        physics.clear_statics()
        physics.destroy()

    # Landing from above
    physics = _make_physics(gravity=(0.0, 900.0))
    try:
        physics.add_static(
            StaticBody(
                position=(0.0, 0.0),
                shapes=[BoxShape(width=240.0, height=16.0, friction=0.5)],
                is_one_way=True,
            )
        )
        h = physics.create_body(
            position=(0.0, -80.0),
            body_type=BodyType.DYNAMIC,
            shapes=[CircleShape(radius=14.0, friction=0.2)],
            mass=1.0,
        )
        for _ in range(90):
            physics.step(1.0 / 60.0)
        pos = physics.get_position(h)
        assert pos is not None and -30.0 <= pos[1] <= 0.0
    finally:
        physics.clear_statics()
        physics.destroy()


@pytest.mark.parametrize("wall_kind", ["seg_0.5px", "box_1px", "box_4px", "box_16px"])
def test_high_speed_bullets_do_not_tunnel_speculative_contacts(wall_kind: str) -> None:
    for speed in (800.0, 2400.0, 6000.0, 15000.0, 50000.0, 100000.0):
        physics = _make_physics(gravity=(0.0, 0.0))
        try:
            if wall_kind == "seg_0.5px":
                shape = SegmentShape(a=(0.0, -120.0), b=(0.0, 120.0), radius=0.5, friction=0.0)
            elif wall_kind == "box_1px":
                shape = BoxShape(width=1.0, height=240.0, friction=0.0)
            elif wall_kind == "box_4px":
                shape = BoxShape(width=4.0, height=240.0, friction=0.0)
            else:
                shape = BoxShape(width=16.0, height=240.0, friction=0.0)
            physics.add_static(StaticBody(position=(300.0, 0.0), shapes=[shape]))
            h = physics.create_body(
                position=(100.0, 0.0),
                body_type=BodyType.DYNAMIC,
                shapes=[CircleShape(radius=5.0, friction=0.0, elasticity=0.0)],
                mass=1.0,
                gravity_scale=0.0,
            )
            physics.set_velocity(h, (speed, 0.0))
            steps = min(120, max(5, int(60.0 * (450.0 / speed)) + 15))
            for _ in range(steps):
                physics.step(1.0 / 60.0)
                pos = physics.get_position(h)
                assert pos is not None and pos[0] <= 320.0, f"{wall_kind} tunneled at {speed}"
        finally:
            physics.clear_statics()
            physics.destroy()


def _measure_bounce(rule: CombineRule, e_a: float = 0.8, e_b: float = 0.2) -> float:
    physics = _make_physics()
    try:
        physics.add_static(
            StaticBody(
                position=(0.0, 300.0),
                shapes=[
                    BoxShape(
                        width=200.0,
                        height=20.0,
                        friction=0.0,
                        elasticity=e_b,
                        elasticity_combine=rule,
                    )
                ],
            )
        )
        h = physics.create_body(
            position=(0.0, 100.0),
            body_type=BodyType.DYNAMIC,
            shapes=[
                CircleShape(
                    radius=12.0,
                    friction=0.0,
                    elasticity=e_a,
                    elasticity_combine=rule,
                )
            ],
            mass=1.0,
            linear_damping=0.0,
        )
        floor_top = 300.0 - 10.0 - 12.0
        drop_h = floor_top - 100.0
        hit = False
        min_y = floor_top
        for _ in range(150):
            physics.step(1.0 / 60.0)
            pos = physics.get_position(h)
            if pos is None:
                continue
            if pos[1] >= floor_top - 4.0:
                hit = True
            if hit:
                min_y = min(min_y, pos[1])
        return max(0.0, floor_top - min_y) / drop_h
    finally:
        physics.clear_statics()
        physics.destroy()


def test_all_six_combine_rules_and_friction_min_max() -> None:
    ratios = {rule: _measure_bounce(rule, 0.8, 0.2) for rule in CombineRule}
    assert ratios[CombineRule.MULTIPLY] < ratios[CombineRule.GEOMETRIC_MEAN]
    assert ratios[CombineRule.MIN] < ratios[CombineRule.AVERAGE]
    assert ratios[CombineRule.AVERAGE] < ratios[CombineRule.MAX]
    assert ratios[CombineRule.MAX] < ratios[CombineRule.CLAMPED_SUM]

    dists: dict[str, float] = {}
    for rule in (CombineRule.MIN, CombineRule.MAX):
        physics = _make_physics()
        try:
            physics.add_static(
                StaticBody(
                    position=(500.0, 200.0),
                    shapes=[BoxShape(width=1200.0, height=20.0, friction=0.1, friction_combine=rule)],
                )
            )
            h = physics.create_body(
                position=(0.0, 178.0),
                body_type=BodyType.DYNAMIC,
                shapes=[BoxShape(width=20.0, height=20.0, friction=0.9, friction_combine=rule)],
                mass=1.0,
                fixed_rotation=True,
            )
            physics.set_velocity(h, (360.0, 0.0))
            for _ in range(90):
                physics.step(1.0 / 60.0)
            pos = physics.get_position(h)
            dists[rule.name] = pos[0] if pos else 0.0
        finally:
            physics.clear_statics()
            physics.destroy()
    assert dists["MIN"] > dists["MAX"] * 2.0


def test_kinematic_and_rotated_one_way_platforms() -> None:
    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        scene = SceneUnit(name="KinOneWay")
        plat_node = NodeUnit(name="Platform")
        plat = plat_node.add_component(PhysicsBody(body_type=BodyType.KINEMATIC, is_one_way=True))
        plat.add_shape(BoxShape(width=220.0, height=16.0, friction=0.5))
        scene.root.attach(plat_node)

        up_node = NodeUnit(name="Up")
        up_node.transform.set_position(0.0, 60.0)
        up_body = up_node.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        up_body.gravity_scale = 0.0
        up_body.add_shape(CircleShape(radius=12.0, friction=0.0))
        enters = 0

        def _on_enter(_info: object) -> None:
            nonlocal enters
            enters += 1

        up_body.on_collision_enter.connect(_on_enter)
        scene.root.attach(up_node)
        plat.on_start()
        up_body.on_start()
        up_body.velocity = (0.0, -400.0)

        for _ in range(30):
            physics.step(1.0 / 60.0)
        up_pos = physics.get_position(up_body._physics_handle) if up_body._physics_handle else None
        assert up_pos is not None and up_pos[1] < -20.0
        assert enters == 0

        down = physics.create_body(
            position=(0.0, -60.0),
            body_type=BodyType.DYNAMIC,
            shapes=[CircleShape(radius=12.0, friction=0.2)],
            mass=1.0,
            gravity_scale=0.0,
        )
        physics.set_velocity(down, (0.0, 260.0))
        for _ in range(30):
            physics.step(1.0 / 60.0)
        down_pos = physics.get_position(down)
        assert down_pos is not None and down_pos[1] < 0.0
    finally:
        physics.destroy()

    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        ang = math.radians(30.0)
        nx, ny = math.sin(ang), -math.cos(ang)
        physics.create_body(
            position=(0.0, 0.0),
            rotation=30.0,
            body_type=BodyType.KINEMATIC,
            shapes=[BoxShape(width=220.0, height=16.0, friction=0.2)],
            is_one_way=True,
        )
        from_below = physics.create_body(
            position=(-nx * 50.0, -ny * 50.0),
            body_type=BodyType.DYNAMIC,
            shapes=[CircleShape(radius=10.0, friction=0.0)],
            mass=1.0,
            gravity_scale=0.0,
        )
        physics.set_velocity(from_below, (nx * 300.0, ny * 300.0))
        from_above = physics.create_body(
            position=(nx * 50.0, ny * 50.0),
            body_type=BodyType.DYNAMIC,
            shapes=[CircleShape(radius=10.0, friction=0.0)],
            mass=1.0,
            gravity_scale=0.0,
        )
        physics.set_velocity(from_above, (-nx * 300.0, -ny * 300.0))
        for _ in range(30):
            physics.step(1.0 / 60.0)
        pb = physics.get_position(from_below) or (0.0, 0.0)
        pa = physics.get_position(from_above) or (0.0, 0.0)
        assert pb[0] * nx + pb[1] * ny > 20.0
        assert pa[0] * nx + pa[1] * ny > 0.0
    finally:
        physics.destroy()


def test_physics_area_overlap_lifecycle_and_signals() -> None:
    from plyunit.services.physics import PhysicsArea

    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        scene = SceneUnit("area_scene")
        node_a = NodeUnit("area_a")
        area_a = PhysicsArea(name="zone_a")
        assert area_a.name == "zone_a"
        shape = BoxShape(width=60.0, height=60.0, friction=0.0)
        area_a.add_shape(shape)
        assert shape.is_sensor is True
        node_a.add_component(area_a)
        scene.root.attach(node_a)

        node_b = NodeUnit("area_b")
        area_b = PhysicsArea(name="zone_b")
        area_b.add_shape(BoxShape(width=60.0, height=60.0, friction=0.0))
        node_b.add_component(area_b)
        scene.root.attach(node_b)

        area_entered: list[PhysicsArea] = []
        area_exited: list[PhysicsArea] = []

        def _on_area_enter(other: PhysicsArea) -> None:
            area_entered.append(other)

        def _on_area_exit(other: PhysicsArea) -> None:
            area_exited.append(other)

        area_a.on_area_entered.connect(_on_area_enter)
        area_a.on_area_exited.connect(_on_area_exit)

        area_a.on_start()
        area_b.on_start()
        # Adding shape after registration triggers sync_area_shapes.
        extra = CircleShape(radius=25.0, friction=0.0)
        area_a.add_shape(extra)
        assert extra.is_sensor is True

        physics.step(1.0 / 60.0)
        assert area_a.has_overlapping_areas() is True
        assert area_b in area_a.get_overlapping_areas()
        assert area_entered == [area_b]

        # Self-enter is ignored; exit emits once.
        area_a._on_area_enter(area_a)
        assert len(area_a.get_overlapping_areas()) == 1
        area_a._on_area_exit(area_b)
        assert area_a.has_overlapping_areas() is False
        assert area_exited == [area_b]

        # Unregister via on_destroy clears overlap sets.
        area_a._on_area_enter(area_b)
        area_a.on_destroy()
        assert area_a.has_overlapping_areas() is False
        assert area_a.has_overlapping_bodies() is False
        assert physics.area_count == 1
    finally:
        physics.destroy()


@pytest.mark.parametrize("is_sensor", [False, True])
def test_exit_event_liveness_symmetric(is_sensor: bool) -> None:
    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        scene = SceneUnit("exit_sym_scene")
        node_a = NodeUnit("a")
        body_a = node_a.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        body_a.add_shape(CircleShape(radius=10.0, friction=0.0, is_sensor=is_sensor))
        scene.root.attach(node_a)

        node_b = NodeUnit("b")
        body_b = node_b.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        body_b.add_shape(CircleShape(radius=10.0, friction=0.0, is_sensor=is_sensor))
        scene.root.attach(node_b)

        body_a.on_start()
        body_b.on_start()
        assert body_a._physics_handle is not None
        assert body_b._physics_handle is not None
        id_a = int(body_a._physics_handle)
        id_b = int(body_b._physics_handle)
        key = (id_a, id_b) if id_a <= id_b else (id_b, id_a)

        exits_a: list[object] = []
        exits_b: list[object] = []
        def _on_exit_a(other: object) -> None:
            exits_a.append(other)

        def _on_exit_b(other: object) -> None:
            exits_b.append(other)

        body_a.on_collision_exit.connect(_on_exit_a)
        body_b.on_collision_exit.connect(_on_exit_b)

        # Simulate active overlap/collision, then mark target `a` destroyed while keeping entry in map.
        if is_sensor:
            physics._active_overlaps[key] = 1
        else:
            physics._active_collisions[key] = 1
        body_a._destroyed = True

        physics._dispatch_events([(False, is_sensor, id_a, id_b, 0.0, 0.0, 0.0, 0.0, 0.0)])
        assert exits_a == []
        assert exits_b == [body_a]
    finally:
        physics.destroy()

