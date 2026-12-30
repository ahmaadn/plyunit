"""Lifecycle verification tests migrated from examples/physics/."""

from __future__ import annotations

import importlib
from typing import cast

import pytest

from plyunit.core.units.node_unit import NodeUnit
from plyunit.core.units.scene_unit import SceneUnit
from plyunit.core.units.unit_registry import UnitRegistry
from plyunit.native import has_physics
from plyunit.services.physics import (
    BodyType,
    BoxShape,
    CircleShape,
    CollisionInfo,
    Physics,
    PhysicsArea,
    PhysicsBody,
    StaticBody,
)
from plyunit.nodes.tilemap._physics_bridge import TileMapPhysicsBridge
from plyunit.nodes.tilemap._types import BakedStaticBody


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
    registry = UnitRegistry()
    monkeypatch.setattr(importlib.import_module("plyunit.core.units.unit"), "units", registry)
    return registry


def test_transform_store_swap_unbind_and_reparent_safety() -> None:
    physics = _make_physics()
    try:
        scene = SceneUnit(name="SlotSwapScene")
        scene.load()
        victim = NodeUnit(name="EarlyVictim")
        victim.transform.set_position(100.0, 0.0)
        bystander = NodeUnit(name="Bystander")
        bystander.transform.set_position(300.0, 50.0)
        mover = NodeUnit(name="LastDynamic")
        mover.transform.set_position(500.0, 0.0)
        mover_body = mover.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        mover_body.add_shape(BoxShape(width=20.0, height=20.0, friction=0.5))

        scene.root.attach(victim)
        scene.root.attach(bystander)
        scene.root.attach(mover)
        scene.sync_hierarchy_and_world_transforms()
        scene._dispatch_update(0.0)

        victim.destroy()
        scene.sync_hierarchy_and_world_transforms()
        for _ in range(30):
            physics.step(1.0 / 60.0)
            scene.sync_hierarchy_and_world_transforms()

        assert mover_body._physics_handle is not None
        mover_phys = physics.get_position(mover_body._physics_handle)
        assert mover_phys is not None
        assert abs(mover.transform.world.position[1] - mover_phys[1]) <= 1.0
        assert abs(bystander.transform.world.position[1] - 50.0) <= 1.0
    finally:
        physics.destroy()

    physics = _make_physics()
    try:
        scene = SceneUnit(name="ReparentScene")
        scene.load()
        dyn = NodeUnit(name="DynNode")
        dyn.transform.set_position(200.0, 0.0)
        dyn_body = dyn.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        dyn_body.add_shape(BoxShape(width=20.0, height=20.0, friction=0.5))
        other = NodeUnit(name="NewParent")
        extra = NodeUnit(name="Bystander2")
        extra.transform.set_position(600.0, 77.0)

        scene.root.attach(dyn)
        scene.root.attach(other)
        scene.root.attach(extra)
        scene.sync_hierarchy_and_world_transforms()
        scene._dispatch_update(0.0)

        scene.root.detach(dyn)
        other.attach(dyn)
        scene.sync_hierarchy_and_world_transforms()
        for _ in range(30):
            physics.step(1.0 / 60.0)
            scene.sync_hierarchy_and_world_transforms()

        assert dyn_body._physics_handle is not None
        dyn_phys = physics.get_position(dyn_body._physics_handle)
        assert dyn_phys is not None
        assert abs(dyn.transform.world.position[1] - dyn_phys[1]) <= 1.0
        assert abs(extra.transform.world.position[1] - 77.0) <= 1.0
    finally:
        physics.destroy()


def test_detach_reattach_pauses_without_slot_hijack_and_rebinds() -> None:
    physics = _make_physics()
    try:
        scene = SceneUnit(name="DetachScene")
        scene.load()
        ghost = NodeUnit(name="Ghost")
        ghost.transform.set_position(100.0, 0.0)
        body = ghost.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        body.add_shape(BoxShape(width=20.0, height=20.0, friction=0.5))
        scene.root.attach(ghost)
        scene.sync_hierarchy_and_world_transforms()
        scene._dispatch_update(0.0)

        assert body._physics_handle is not None
        count_before = physics.body_count
        pos_before = physics.get_position(body._physics_handle)
        scene.root.detach(ghost)
        assert physics.body_count == count_before

        innocent = NodeUnit(name="InnocentUI")
        innocent.transform.set_position(400.0, 42.0)
        scene.root.attach(innocent)
        scene.sync_hierarchy_and_world_transforms()
        for _ in range(30):
            physics.step(1.0 / 60.0)
            scene.sync_hierarchy_and_world_transforms()

        pos_detached = physics.get_position(body._physics_handle)
        assert pos_before is not None and pos_detached is not None
        assert abs(pos_detached[1] - pos_before[1]) < 1e-3
        assert abs(innocent.transform.world.position[1] - 42.0) <= 1.0

        scene.root.attach(ghost)
        scene.sync_hierarchy_and_world_transforms()
        for _ in range(15):
            physics.step(1.0 / 60.0)
            scene.sync_hierarchy_and_world_transforms()
        phys_pos = physics.get_position(body._physics_handle)
        assert phys_pos is not None
        assert abs(ghost.transform.world.position[1] - phys_pos[1]) <= 1.0
    finally:
        physics.destroy()


def test_callback_destroy_area_ref_leak_and_clear_statics() -> None:
    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        scene = SceneUnit(name="CbDestroy")
        na = NodeUnit(name="A")
        ba = na.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        ba.gravity_scale = 0.0
        ba.add_shape(CircleShape(radius=20.0, friction=0.0))

        nb = NodeUnit(name="B")
        nb.transform.set_position(30.0, 0.0)
        bb = nb.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        bb.gravity_scale = 0.0
        bb.add_shape(CircleShape(radius=20.0, friction=0.0))

        fired_on_dead: list[str] = []
        destroyed = {"b": False}

        def on_a(_info: object) -> None:
            if not destroyed["b"]:
                destroyed["b"] = True
                nb.destroy()

        def on_b(_info: object) -> None:
            if destroyed["b"]:
                fired_on_dead.append("B_fired_after_destroy")

        ba.on_collision_enter.connect(on_a)
        bb.on_collision_enter.connect(on_b)
        scene.root.attach(na)
        scene.root.attach(nb)
        ba.on_start()
        bb.on_start()
        physics.step(1.0 / 60.0)
        assert fired_on_dead == []
    finally:
        physics.destroy()

    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        scene = SceneUnit(name="AreaLeak")
        zn = NodeUnit(name="Zone")
        area = zn.add_component(PhysicsArea(name="Zone"))
        area.add_shape(BoxShape(width=80.0, height=80.0, friction=0.0))
        exits: list[object] = []
        area.on_body_exited.connect(lambda b: exits.append(b))

        bn = NodeUnit(name="Target")
        body = bn.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        body.gravity_scale = 0.0
        body.add_shape(CircleShape(radius=15.0, friction=0.0))
        scene.root.attach(zn)
        scene.root.attach(bn)
        area.on_start()
        body.on_start()
        physics.step(1.0 / 60.0)
        assert body in area.get_overlapping_bodies()
        bn.destroy()
        physics.step(1.0 / 60.0)
        assert body not in area.get_overlapping_bodies()
        assert len(exits) >= 1
    finally:
        physics.destroy()

    physics = _make_physics()
    try:
        physics.add_static(StaticBody(position=(0.0, 50.0), shapes=[BoxShape(width=200.0, height=20.0, friction=0.5)]))
        physics.create_body(
            position=(0.0, 20.0),
            body_type=BodyType.DYNAMIC,
            shapes=[BoxShape(width=20.0, height=20.0, friction=0.5)],
            mass=1.0,
        )
        for _ in range(20):
            physics.step(1.0 / 60.0)
        physics.clear_statics()
        physics.step(1.0 / 60.0)
        assert physics.last_step_profile.arbiter_count == 0
    finally:
        physics.destroy()


def test_shape_hotswap_and_tilemap_bridge_atomicity() -> None:
    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        scene = SceneUnit(name="ReplaceScene")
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
        assert len(physics.point_query(0.0, 0.0)) > 0
        assert len(physics.point_query(500.0, 0.0)) == 0
    finally:
        physics.destroy()

    physics = _make_physics(gravity=(0.0, 0.0))
    physics.profile_enabled = True
    try:
        physics.add_static(StaticBody(position=(0.0, 0.0), shapes=[BoxShape(width=40.0, height=40.0, friction=0.0)]))
        scene = SceneUnit(name="SwapCollide")
        n = NodeUnit(name="Actor")
        b = n.add_component(PhysicsBody(body_type=BodyType.KINEMATIC, mass=1.0))
        b.add_shape(CircleShape(radius=25.0, friction=0.0))
        scene.root.attach(n)
        b.on_start()
        physics.step(1.0 / 60.0)
        assert physics.last_step_profile.arbiter_count > 0
        b.shapes = [CircleShape(radius=5.0, offset=(500.0, 0.0), friction=0.0)]
        physics.sync_body_shapes(b)
        physics.step(1.0 / 60.0)
        assert physics.last_step_profile.arbiter_count == 0
    finally:
        physics.clear_statics()
        physics.destroy()

    physics = _make_physics()
    try:
        bridge = TileMapPhysicsBridge(physics, tile_size=32, chunk_size=16)
        bridge.spawn_bodies([
            cast(
                BakedStaticBody,
                {
                    "world_pos": (0.0, 100.0),
                    "shape": {"kind": "box", "offset": (-100.0, 0.0), "size": (200.0, 32.0)},
                },
            )
        ])
        ball = physics.create_body(
            position=(0.0, 40.0),
            body_type=BodyType.DYNAMIC,
            shapes=[CircleShape(radius=12.0, friction=0.5)],
            mass=1.0,
        )
        for _ in range(45):
            physics.step(1.0 / 60.0)
        pos = physics.get_position(ball)
        assert pos is not None and pos[1] <= 140.0
    finally:
        physics.clear_statics()
        physics.destroy()

    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        bridge = TileMapPhysicsBridge(physics, tile_size=32, chunk_size=16)
        with pytest.raises(ValueError):
            bridge.spawn_bodies([
                {
                    "world_pos": (0.0, 0.0),
                    "shape": {"kind": "box", "offset": (0.0, 0.0), "size": (32.0, 32.0)},
                    "physics_layer": 1,
                    "physics_mask": 1,
                    "is_one_way": False,
                    "friction": 0.5,
                    "restitution": 0.0,
                },
                {
                    "world_pos": (64.0, 0.0),
                    "shape": {"kind": "circle", "offset": (0.0, 0.0), "radius": 0.0},
                    "physics_layer": 1,
                    "physics_mask": 1,
                    "is_one_way": False,
                    "friction": 0.5,
                    "restitution": 0.0,
                },
            ])
        assert physics.static_count == 0
        with pytest.raises(ValueError):
            bridge.spawn_bodies([
                {
                    "world_pos": (0.0, 0.0),
                    "shape": {"kind": "box", "offset": (0.0, 0.0), "size": (0.0, 0.0)},
                    "physics_layer": 1,
                    "physics_mask": 1,
                    "is_one_way": False,
                    "friction": 0.5,
                    "restitution": 0.0,
                }
            ])
        assert physics.static_count == 0
    finally:
        physics.clear_statics()
        physics.destroy()


def test_cross_scene_detach_reattach_preserves_state_and_sensor_matrix() -> None:
    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        scene = SceneUnit(name="PreserveScene")
        scene.load()
        anchor = physics.create_body(
            position=(0.0, 0.0),
            body_type=BodyType.KINEMATIC,
            shapes=[CircleShape(radius=8.0, friction=0.0)],
        )
        n = NodeUnit(name="Bob")
        n.transform.set_position(60.0, 0.0)
        body = n.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        body.gravity_scale = 0.0
        body.add_shape(CircleShape(radius=10.0, friction=0.0))
        scene.root.attach(n)
        scene.sync_hierarchy_and_world_transforms()
        scene._dispatch_update(0.0)
        assert body._physics_handle is not None
        orig_handle = body._physics_handle
        body.velocity = (0.0, 120.0)
        jid = physics.add_pin_joint(anchor, orig_handle, anchor_a=(60.0, 0.0))

        scene.root.detach(n)
        for _ in range(15):
            physics.step(1.0 / 60.0)
        paused_x = (physics.get_position(orig_handle) or (0.0, 0.0))[0]
        assert abs(paused_x - 60.0) < 1e-2

        scene.root.attach(n)
        scene.sync_hierarchy_and_world_transforms()
        assert body._physics_handle == orig_handle
        assert body.velocity[1] > 100.0
        for _ in range(10):
            physics.step(1.0 / 60.0)
            scene.sync_hierarchy_and_world_transforms()
        after_pos = physics.get_position(orig_handle) or (0.0, 0.0)
        assert abs(after_pos[1] - n.transform.world.position[1]) < 1.0
        physics.remove_joint(jid)
    finally:
        physics.destroy()

    unit_mod = importlib.import_module("plyunit.core.units.unit")
    old_reg = unit_mod.units
    reg_a = UnitRegistry()
    reg_b = UnitRegistry()
    unit_mod.units = reg_a
    p_a = _make_physics(gravity=(0.0, 0.0))
    unit_mod.units = reg_b
    p_b = _make_physics(gravity=(0.0, 0.0))
    try:
        scene_a = SceneUnit(name="SceneA")
        scene_a.root.global_units = reg_a
        scene_a.load()
        scene_b = SceneUnit(name="SceneB")
        scene_b.root.global_units = reg_b
        scene_b.load()
        node = NodeUnit(name="Traveler")
        node.global_units = reg_a
        node.units = reg_a
        body = node.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        body.gravity_scale = 0.0
        body.add_shape(CircleShape(radius=10.0, friction=0.0))
        scene_a.root.attach(node)
        scene_a.sync_hierarchy_and_world_transforms()
        scene_a._dispatch_update(0.0)
        assert p_a.body_count == 1 and p_b.body_count == 0

        scene_a.root.detach(node)
        node.global_units = reg_b
        node.units = reg_b
        scene_b.root.attach(node)
        scene_b.sync_hierarchy_and_world_transforms()
        assert p_a.body_count == 0 and p_b.body_count == 1
    finally:
        unit_mod.units = old_reg
        p_a.destroy()
        p_b.destroy()

    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        physics.add_static(StaticBody(position=(0.0, 0.0), shapes=[BoxShape(width=40.0, height=40.0, friction=0.0)]))
        scene = SceneUnit(name="BodySensor")
        scene.load()
        n = NodeUnit(name="Probe")
        b = n.add_component(PhysicsBody(body_type=BodyType.KINEMATIC))
        b.add_shape(CircleShape(radius=12.0, friction=0.0, is_sensor=True))
        enters: list[CollisionInfo] = []
        exits: list[object] = []
        b.on_collision_enter.connect(lambda info: enters.append(info))
        b.on_collision_exit.connect(lambda other: exits.append(other))
        scene.root.attach(n)
        scene._dispatch_update(0.0)
        physics.step(1.0 / 60.0)
        n.transform.set_position(200.0, 0.0)
        scene.sync_hierarchy_and_world_transforms()
        physics.step(1.0 / 60.0)
        physics.step(1.0 / 60.0)
        assert len(enters) == 1 and enters[0].total_impulse == 0.0 and len(exits) == 1
    finally:
        physics.clear_statics()
        physics.destroy()

    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        scene = SceneUnit(name="AreaMatrix")
        a1_n = NodeUnit(name="A1")
        a1 = a1_n.add_component(PhysicsArea())
        a1.add_shape(BoxShape(width=40.0, height=40.0, friction=0.0))
        a1.monitoring = False
        entered_bodies: list[object] = []
        entered_areas: list[object] = []
        a1.on_body_entered.connect(lambda x: entered_bodies.append(x))
        a1.on_area_entered.connect(lambda x: entered_areas.append(x))

        a2_n = NodeUnit(name="A2")
        a2 = a2_n.add_component(PhysicsArea())
        a2.add_shape(BoxShape(width=40.0, height=40.0, friction=0.0))
        a2.monitorable = False

        bn = NodeUnit(name="Body")
        bb = bn.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        bb.gravity_scale = 0.0
        bb.add_shape(CircleShape(radius=10.0, friction=0.0))
        scene.root.attach(a1_n)
        scene.root.attach(a2_n)
        scene.root.attach(bn)
        a1.on_start()
        a2.on_start()
        bb.on_start()
        physics.step(1.0 / 60.0)
        assert len(entered_bodies) == 0
        a1.monitoring = True
        assert bb in entered_bodies
        assert a2 not in entered_areas
    finally:
        physics.destroy()


def test_enabled_pauses_body_and_area_and_filters_iter_states() -> None:
    physics = _make_physics(gravity=(0.0, 0.0))
    try:
        scene = SceneUnit(name="EnabledToggle")
        bn = NodeUnit(name="Body")
        body = bn.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
        body.gravity_scale = 0.0
        body.add_shape(CircleShape(radius=10.0, friction=0.0))
        body.enabled = False

        an = NodeUnit(name="Area")
        area = an.add_component(PhysicsArea(name="Area"))
        area.add_shape(BoxShape(width=40.0, height=40.0, friction=0.0))
        area.enabled = False

        scene.root.attach(bn)
        scene.root.attach(an)
        body.on_start()
        area.on_start()

        # Disabled from init -> paused immediately and excluded by default iterators.
        assert list(physics.iter_body_states()) == []
        assert list(physics.iter_dynamic_states()) == []
        assert list(physics.iter_area_states()) == []
        assert len(list(physics.iter_body_states(include_paused=True))) == 1
        assert len(list(physics.iter_area_states(include_paused=True))) == 1

        # Re-enabling makes them visible to iterators and resumes simulation.
        body.enabled = True
        area.enabled = True
        assert len(list(physics.iter_body_states())) == 1
        assert len(list(physics.iter_dynamic_states())) == 1
        assert len(list(physics.iter_area_states())) == 1

        # Detach keeps paused state if enabled=False when reattaching.
        body.enabled = False
        scene.root.detach(bn)
        scene.root.attach(bn)
        assert list(physics.iter_body_states()) == []
    finally:
        physics.destroy()
