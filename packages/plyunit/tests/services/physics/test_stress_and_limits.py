"""Stress, fuzz, limits, and native-API tests migrated from examples/physics/."""

from __future__ import annotations

import importlib
import math
import random

import pytest

from plyunit.core.schema_config import AppConfig, GraphicsConfig, PhysicsConfig
from plyunit.core.units.node_unit import NodeUnit
from plyunit.core.units.scene_unit import SceneUnit
from plyunit.native import has_physics, load_physics
from plyunit.services.physics import (
    AABB,
    BodyType,
    BoxShape,
    CircleShape,
    CollisionInfo,
    Physics,
    PhysicsBody,
    PhysicsBodyCreateInfo,
    PhysicsShape,
    PolygonShape,
    SegmentShape,
    StaticBody,
)


def _make_physics(
    *,
    gravity: tuple[float, float] = (0.0, 900.0),
    length_unit: float = 100.0,
    sleep_time_threshold: float = 0.5,
    damping: float = 1.0,
) -> Physics:
    if not has_physics():
        pytest.skip("plyunit._native built without --rapier")
    return Physics(
        gravity=gravity,
        length_unit=length_unit,
        sleep_time_threshold=sleep_time_threshold,
        idle_speed_threshold=10.0,
        iterations=4,
        damping=damping,
    )


def _is_finite_pair(pt: tuple[float, float] | None) -> bool:
    return pt is not None and math.isfinite(pt[0]) and math.isfinite(pt[1])


@pytest.fixture(autouse=True)
def isolated_registry(monkeypatch: pytest.MonkeyPatch):
    from plyunit.core.units.unit_registry import UnitRegistry

    registry = UnitRegistry()
    monkeypatch.setattr(importlib.import_module("plyunit.core.units.unit"), "units", registry)
    return registry


def test_mass_ratio_packing_and_all_sensor_dynamic_body() -> None:
    for ratio in (10, 100, 1000, 10000, 100000):
        physics = _make_physics()
        try:
            physics.add_static(StaticBody(position=(0.0, 100.0), shapes=[BoxShape(width=240.0, height=20.0, friction=0.8)]))
            light = physics.create_body(
                position=(0.0, 75.0),
                body_type=BodyType.DYNAMIC,
                shapes=[BoxShape(width=30.0, height=30.0, friction=0.8)],
                mass=1.0,
            )
            heavy = physics.create_body(
                position=(0.0, 30.0),
                body_type=BodyType.DYNAMIC,
                shapes=[BoxShape(width=50.0, height=50.0, friction=0.8)],
                mass=float(ratio),
            )
            for _ in range(180):
                physics.step(1.0 / 60.0)
            pl = physics.get_position(light)
            ph = physics.get_position(heavy)
            assert _is_finite_pair(pl) and _is_finite_pair(ph)
            if ratio <= 100 and pl is not None:
                assert pl[1] + 15.0 - 90.0 <= 5.0
        finally:
            physics.clear_statics()
            physics.destroy()

    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        shapes: list[PhysicsShape] = [
            CircleShape(radius=4.0, offset=(i * 10.0, 0.0), friction=0.0) for i in range(20)
        ]
        h = physics.create_body(
            position=(0.0, 0.0),
            body_type=BodyType.DYNAMIC,
            shapes=shapes,
            mass=0.01,
            gravity_scale=0.0,
        )
        physics.apply_impulse(h, 1.0, 0.0)
        physics.step(1.0 / 60.0)
        vx = physics.get_velocity(h)[0]
        eff_mass = 1.0 / vx
        assert abs(eff_mass - 0.01) < 0.003
    finally:
        physics.destroy()

    physics = _make_physics()
    try:
        h = physics.create_body(
            position=(0.0, 0.0),
            body_type=BodyType.DYNAMIC,
            shapes=[CircleShape(radius=12.0, friction=0.0, is_sensor=True)],
            mass=2.0,
        )
        physics.apply_impulse(h, 20.0, 0.0)
        physics.step(1.0 / 60.0)
        pos = physics.get_position(h)
        vel = physics.get_velocity(h)
        assert _is_finite_pair(pos) and math.isfinite(vel[0]) and math.isfinite(vel[1])
    finally:
        physics.destroy()


def test_extreme_scale_coords_length_unit_damping_and_gravity() -> None:
    for size in (0.2, 1.0, 10000.0):
        physics = _make_physics()
        try:
            physics.add_static(
                StaticBody(
                    position=(0.0, size * 2.0),
                    shapes=[BoxShape(width=max(200.0, size * 4.0), height=max(20.0, size * 0.5), friction=0.8)],
                )
            )
            h = physics.create_body(
                position=(0.0, 0.0),
                body_type=BodyType.DYNAMIC,
                shapes=[BoxShape(width=size, height=size, friction=0.8)],
                mass=1.0,
            )
            for _ in range(90):
                physics.step(1.0 / 60.0)
            assert _is_finite_pair(physics.get_position(h))
        finally:
            physics.clear_statics()
            physics.destroy()

    physics = _make_physics()
    try:
        origin_x = 1_000_000.0
        physics.add_static(
            StaticBody(position=(origin_x, 1_000_100.0), shapes=[BoxShape(width=200.0, height=20.0, friction=0.8)])
        )
        h = physics.create_body(
            position=(origin_x, 1_000_000.0),
            body_type=BodyType.DYNAMIC,
            shapes=[BoxShape(width=20.0, height=20.0, friction=0.8)],
            mass=1.0,
        )
        for _ in range(90):
            physics.step(1.0 / 60.0)
        pos = physics.get_position(h)
        assert _is_finite_pair(pos) and pos is not None and abs(pos[0] - origin_x) < 1.0
    finally:
        physics.clear_statics()
        physics.destroy()

    for lu in (1.0, 10.0, 100.0, 1000.0):
        physics = _make_physics(length_unit=lu)
        try:
            physics.add_static(StaticBody(position=(0.0, 100.0), shapes=[BoxShape(width=200.0, height=20.0, friction=0.8)]))
            h = physics.create_body(
                position=(0.0, 0.0),
                body_type=BodyType.DYNAMIC,
                shapes=[BoxShape(width=24.0, height=24.0, friction=0.8)],
                mass=1.0,
            )
            for _ in range(90):
                physics.step(1.0 / 60.0)
            assert _is_finite_pair(physics.get_position(h))
        finally:
            physics.clear_statics()
            physics.destroy()

    with pytest.raises(ValueError):
        _make_physics(gravity=(0.0, 0.0), damping=2.0, sleep_time_threshold=999.0)

    physics = _make_physics(gravity=(0.0, 100000.0))
    try:
        physics.add_static(StaticBody(position=(0.0, 200.0), shapes=[BoxShape(width=400.0, height=20.0, friction=0.5)]))
        h = physics.create_body(
            position=(0.0, 0.0),
            body_type=BodyType.DYNAMIC,
            shapes=[CircleShape(radius=10.0, friction=0.5)],
            mass=1.0,
        )
        for _ in range(60):
            physics.step(1.0 / 60.0)
        pos = physics.get_position(h)
        assert _is_finite_pair(pos) and pos is not None and pos[1] <= 230.0
    finally:
        physics.clear_statics()
        physics.destroy()


def _run_twin_world(seed: int, n_bodies: int = 120) -> list[tuple[float, float, float]]:
    rng = random.Random(seed)
    physics = _make_physics()
    try:
        physics.add_static(StaticBody(position=(400.0, 580.0), shapes=[BoxShape(width=760.0, height=40.0, friction=0.6)]))
        physics.add_static(StaticBody(position=(20.0, 300.0), shapes=[BoxShape(width=40.0, height=560.0, friction=0.6)]))
        physics.add_static(StaticBody(position=(780.0, 300.0), shapes=[BoxShape(width=40.0, height=560.0, friction=0.6)]))
        handles = []
        for i in range(n_bodies):
            x = 120.0 + (i % 15) * 38.0 + rng.uniform(-1.0, 1.0)
            y = 80.0 + (i // 15) * 34.0
            handles.append(
                physics.create_body(
                    position=(x, y),
                    rotation=rng.uniform(-15.0, 15.0),
                    body_type=BodyType.DYNAMIC,
                    shapes=[
                        BoxShape(width=22.0, height=22.0, friction=0.6)
                        if i % 2 == 0
                        else CircleShape(radius=11.0, friction=0.5)
                    ],
                    mass=1.0,
                )
            )
        for _ in range(180):
            physics.step(1.0 / 60.0)
        return [physics.get_body_state(h) or (0.0, 0.0, 0.0) for h in handles]
    finally:
        physics.clear_statics()
        physics.destroy()


def test_dt_spikes_sleep_threshold_and_twin_world_determinism() -> None:
    for dt in (1.0 / 240.0, 1.0 / 60.0, 1.0 / 10.0, 1.0, 5.0):
        physics = _make_physics(sleep_time_threshold=999.0)
        try:
            physics.add_static(StaticBody(position=(0.0, 200.0), shapes=[BoxShape(width=400.0, height=20.0, friction=0.5)]))
            h = physics.create_body(
                position=(0.0, 0.0),
                body_type=BodyType.DYNAMIC,
                shapes=[BoxShape(width=24.0, height=24.0, friction=0.5)],
                mass=1.0,
            )
            for _ in range(3):
                physics.step(dt)
            assert _is_finite_pair(physics.get_position(h))
        finally:
            physics.clear_statics()
            physics.destroy()

    physics = _make_physics(gravity=(0.0, 0.0), sleep_time_threshold=0.1)
    try:
        with pytest.raises(ValueError):
            physics.set_sleeping(True, -1.0)
    finally:
        physics.destroy()

    run_a = _run_twin_world(12345, n_bodies=120)
    run_b = _run_twin_world(12345, n_bodies=120)
    assert run_a == run_b


def test_query_event_contact_cloud_deduplicates_contacts() -> None:
    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        infos = [
            PhysicsBodyCreateInfo(
                position=(float((i % 20) * 10), float((i // 20) * 10)),
                body_type=BodyType.DYNAMIC,
                shapes=[CircleShape(radius=14.0, friction=0.0)],
                mass=1.0,
                gravity_scale=0.0,
            )
            for i in range(100)
        ]
        handles = physics.create_body_batch(infos)
        physics.step(1.0 / 60.0)
        hits = physics.area_query(AABB(-50.0, -50.0, 500.0, 1000.0))
        assert len(hits) == 100
        pts = list(physics.iter_contact_points())
        unique_pts = {(round(p[0], 4), round(p[1], 4)) for p in pts}
        assert len(pts) == len(unique_pts)
        physics.destroy_body_batch(handles)
        assert physics.body_count == 0
    finally:
        physics.destroy()


@pytest.mark.parametrize(
    "action",
    [
        "config_nan_length_unit",
        "config_nan_gravity",
        "config_neg_sleep",
        "step_nan",
        "step_inf",
        "set_gravity_nan",
        "set_damping_nan",
        "apply_impulse_nan",
        "apply_impulse_inf",
        "apply_force_nan",
        "circle_radius_nan",
        "box_width_nan",
        "mass_nan",
        "set_body_state_nan",
        "set_velocity_inf",
    ],
)
def test_nan_inf_negative_fuzz_rejected(action: str) -> None:
    nan = float("nan")
    inf = float("inf")
    if action == "config_nan_length_unit":
        with pytest.raises(ValueError):
            PhysicsConfig(gravity=(0.0, 900.0), length_unit=nan).validate()
        return
    if action == "config_nan_gravity":
        with pytest.raises(ValueError):
            PhysicsConfig(gravity=(nan, 0.0)).validate()
        return
    if action == "config_neg_sleep":
        with pytest.raises(ValueError):
            PhysicsConfig(gravity=(0.0, 900.0), sleep_time_threshold=-1.0).validate()
        return

    physics = _make_physics()
    try:
        h = physics.create_body(
            position=(0.0, 0.0),
            body_type=BodyType.DYNAMIC,
            shapes=[CircleShape(radius=10.0, friction=0.5)],
            mass=1.0,
        )
        with pytest.raises(ValueError):
            if action == "step_nan":
                physics.step(nan)
            elif action == "step_inf":
                physics.step(inf)
            elif action == "set_gravity_nan":
                physics.set_gravity(nan, 0.0)
            elif action == "set_damping_nan":
                physics.set_damping(nan)
            elif action == "apply_impulse_nan":
                physics.apply_impulse(h, nan, 0.0)
            elif action == "apply_impulse_inf":
                physics.apply_impulse(h, inf, 0.0)
            elif action == "apply_force_nan":
                physics.apply_force(h, nan, 0.0)
            elif action == "circle_radius_nan":
                physics.create_body(
                    position=(50.0, 0.0),
                    body_type=BodyType.DYNAMIC,
                    shapes=[CircleShape(radius=nan, friction=0.5)],
                    mass=1.0,
                )
            elif action == "box_width_nan":
                physics.create_body(
                    position=(50.0, 0.0),
                    body_type=BodyType.DYNAMIC,
                    shapes=[BoxShape(width=nan, height=20.0, friction=0.5)],
                    mass=1.0,
                )
            elif action == "mass_nan":
                physics.create_body(
                    position=(50.0, 0.0),
                    body_type=BodyType.DYNAMIC,
                    shapes=[CircleShape(radius=10.0, friction=0.5)],
                    mass=nan,
                )
            elif action == "set_body_state_nan":
                physics.set_body_state(h, position=(nan, 0.0))
            elif action == "set_velocity_inf":
                physics.set_velocity(h, (inf, 0.0))
    finally:
        physics.destroy()


@pytest.mark.parametrize(
    "shape",
    [
        BoxShape(width=20.0, height=20.0, radius=15.0, friction=0.0),
        BoxShape(width=-10.0, height=0.0, friction=0.0),
        SegmentShape(a=(-10.0, 0.0), b=(10.0, 0.0), radius=-5.0, friction=0.0),
        SegmentShape(a=(0.0, 0.0), b=(0.0, 0.0), radius=2.0, friction=0.0),
        PolygonShape(vertices=[(0.0, 0.0), (10.0, 0.0)], friction=0.0),
        PolygonShape(vertices=[(0.0, 0.0), (10.0, 0.0), (20.0, 0.0)], friction=0.0),
        PolygonShape(vertices=[(0.0, 0.0), (0.0, 0.0), (0.0, 0.0)], friction=0.0),
        PolygonShape(
            vertices=[(0.0, 0.0), (40.0, 0.0), (40.0, 10.0), (10.0, 10.0), (10.0, 40.0), (0.0, 40.0)],
            friction=0.0,
        ),
        PolygonShape(vertices=[(0.0, 0.0), (40.0, 40.0), (40.0, 0.0), (0.0, 40.0)], friction=0.0),
    ],
)
def test_degenerate_geometry_rejected(shape: PhysicsShape) -> None:
    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        with pytest.raises(ValueError):
            physics.create_body(position=(0.0, 0.0), body_type=BodyType.DYNAMIC, shapes=[shape], mass=1.0)
    finally:
        physics.destroy()


def test_contacts_origin_preserved_and_legacy_config_rejected() -> None:
    physics = _make_physics()
    try:
        physics.add_static(StaticBody(position=(0.0, 10.0), shapes=[BoxShape(width=200.0, height=20.0, friction=0.5)]))
        scene = SceneUnit(name="OriginContact")
        node = NodeUnit(name="Box")
        node.transform.set_position(0.0, -15.0)
        body = node.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        body.add_shape(BoxShape(width=30.0, height=30.0, friction=0.5))
        events: list[CollisionInfo] = []
        body.on_collision_enter.connect(lambda info: events.append(info))
        scene.root.attach(node)
        body.on_start()
        for _ in range(30):
            physics.step(1.0 / 60.0)
        assert events
        assert len(events[0].points) >= 1
        # Documented Rapier Started-event timing limits
        assert len(events[0].points) <= 1
        assert events[0].total_impulse == 0.0

        with pytest.raises(TypeError):
            physics.configure_space(enable_spatial_hash=True)  # type: ignore[call-arg]
    finally:
        physics.clear_statics()
        physics.destroy()

    with pytest.raises(ValueError):
        AppConfig.from_dict({
            "title": "LegacyCfg",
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
        })


def test_native_api_edge_cases_and_wrapper_parity_smoke() -> None:
    if not has_physics():
        pytest.skip("plyunit._native built without --rapier")
    native = load_physics()
    assert isinstance(native.version(), str) and len(native.version()) > 0

    circle = (0, (0.0, 0.0), (10.0, 0.0, 0.0, 0.0, 0.0), None, False, 0.5, 0.0, (1, 0xFFFFFFFF, 0), False, 0, 0)
    w = native.NativePhysicsWorld(gravity_x=0.0, gravity_y=0.0)
    w.add_body(1, 0, 0.0, 0.0, 0.0, 1.0, False, 0.0, 0.0, 0.0, [circle])
    w.set_body_state(1, x=123.0)
    w.set_body_state(1, vx=200.0)
    st = w.get_body_state(1)
    assert st is not None and abs(st[0] - 123.0) < 1e-4
    assert abs(w.get_velocity(1)[0] - 200.0) < 1e-4

    w2 = native.NativePhysicsWorld(gravity_x=0.0, gravity_y=0.0)
    w2.add_body(42, 2, 0.0, 0.0, 0.0, 0.0, True, 0.0, 0.0, 0.0, [circle])
    with pytest.raises(ValueError):
        w2.add_body(42, 2, 500.0, 0.0, 0.0, 0.0, True, 0.0, 0.0, 0.0, [circle])

    w3 = native.NativePhysicsWorld(gravity_x=0.0, gravity_y=0.0)
    w3.add_body(1, 1, 0.0, 0.0, 0.0, 1.0, False, 0.0, 0.0, 0.0, [circle])
    with pytest.raises(ValueError):
        w3.set_kinematic_target(1, 10.0, 0.0, 0.0, 0.0)

    w4 = native.NativePhysicsWorld(gravity_x=0.0, gravity_y=900.0)
    w4.add_body(1, 0, 0.0, 0.0, 0.0, 1.0, False, 1.0, 0.0, 0.0, [circle])
    w4.step(0.0)
    st0 = w4.get_body_state(1)
    assert st0 is not None and math.isfinite(st0[1])
    with pytest.raises(ValueError):
        w4.step(float("nan"))

    w5 = native.NativePhysicsWorld(gravity_x=0.0, gravity_y=0.0)
    w5.add_body(1, 0, 0.0, 0.0, 0.0, 1.0, False, 0.0, 0.0, 0.0, [circle])
    w5.add_body(2, 0, 10.0, 0.0, 0.0, 1.0, False, 0.0, 0.0, 0.0, [circle])
    _, _, _, _, events = w5.step(1.0 / 60.0)
    assert events and len(events[0]) == 9

    # Lightweight smoke parity for bulk vs component paths (full sweep lives in benchmarks/)
    physics = _make_physics()
    try:
        physics.add_static(StaticBody(position=(600.0, 600.0), shapes=[BoxShape(width=1400.0, height=24.0, friction=0.6)]))
        scene = SceneUnit(name="BenchSmoke")
        for i in range(50):
            node = NodeUnit(name="B")
            node.transform.set_position(60.0 + (i % 25) * 22.0, 40.0 + (i // 25) * 22.0)
            body = node.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
            body.add_shape(CircleShape(radius=8.0, friction=0.4))
            scene.root.attach(node)
            body.on_start()
        scene.sync_hierarchy_and_world_transforms()
        for _ in range(10):
            physics.step(1.0 / 60.0)
            scene.sync_hierarchy_and_world_transforms()
        assert physics.body_count == 50
    finally:
        physics.clear_statics()
        physics.destroy()
