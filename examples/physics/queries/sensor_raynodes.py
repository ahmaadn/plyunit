"""12 — Sensors, PhysicsArea, RayCast2D & ShapeCast2D Live Scene."""

from __future__ import annotations

import math

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene


class SensorRayNodesScene(PhysicsExampleScene):
    """Live PhysicsArea monitoring/monitorable toggles and moving cast nodes."""

    default_gravity = (0.0, 0.0)
    default_debug_draw = True
    control_hint = "LMB: Spawn drifting sensor-target ball"
    persisted_attrs = ("_area_a_monitoring", "_area_b_monitorable")

    def build_scene(self) -> None:
        self._time = 0.0
        self._events_log: list[str] = []
        self._area_a_monitoring = True
        self._area_b_monitorable = True
        self.restore_controls()
        self._area_a: pu.PhysicsArea | None = None
        self._area_b: pu.PhysicsArea | None = None
        self._rig_node: pu.NodeUnit | None = None
        self._ray: pu.RayCast2D | None = None
        self._scast: pu.ShapeCast2D | None = None

        self.spawn_static(
            pu.StaticBody(
                position=(1040.0, 380.0),
                shapes=[pu.BoxShape(width=44.0, height=260.0, friction=0.0)],
            )
        )

        # Primary PhysicsArea
        _, self._area_a = self.spawn_area(
            "AreaA",
            position=(590.0, 340.0),
            shapes=[pu.BoxShape(width=180.0, height=160.0, friction=0.0)],
            monitoring=self._area_a_monitoring,
        )
        self._area_a.on_body_entered.connect(lambda _b: self._log("AreaA: body ENTER"))
        self._area_a.on_body_exited.connect(lambda _b: self._log("AreaA: body EXIT"))
        self._area_a.on_area_entered.connect(lambda _a: self._log("AreaA: area ENTER"))
        self._area_a.on_area_exited.connect(lambda _a: self._log("AreaA: area EXIT"))
        self.add_label("Area A (monitoring)", 520.0, 236.0, color=(255, 224, 96, 255))

        # Secondary overlapping PhysicsArea
        _, self._area_b = self.spawn_area(
            "AreaB",
            position=(680.0, 340.0),
            shapes=[pu.BoxShape(width=110.0, height=110.0, friction=0.0)],
            monitorable=self._area_b_monitorable,
            fill=(110, 210, 255, 65),
            border=(140, 230, 255, 230),
        )
        self.add_label("Area B (monitorable)", 640.0, 405.0, color=(140, 230, 255, 255))

        # Sensor PhysicsBody (emits collision signals with zero impulse)
        _, sensor_body = self.spawn_body(
            "SensorBody",
            position=(590.0, 560.0),
            body_type=pu.BodyType.KINEMATIC,
            shapes=[
                pu.BoxShape(width=120.0, height=70.0, friction=0.0, is_sensor=True)
            ],
        )
        sensor_body.on_collision_enter.connect(
            lambda info: self._log(
                f"SensorBody ENTER (impulse={info.total_impulse:.1f})"
            )
        )
        sensor_body.on_collision_exit.connect(lambda _o: self._log("SensorBody EXIT"))
        self.add_label(
            "PhysicsBody(is_sensor=True)", 492.0, 502.0, color=(255, 212, 92, 255)
        )

        # Moving parent carrying both RayCast2D and ShapeCast2D
        self._rig_node = pu.NodeUnit(name="RayRig")
        self._rig_node.transform.set_position(810.0, 380.0)
        self._ray = pu.RayCast2D(name="RigRay", target_position=(290.0, -40.0))
        self._scast = pu.ShapeCast2D(
            name="RigShapeCast",
            shape=pu.BoxShape(width=26.0, height=26.0, radius=6.0, friction=0.0),
            target_position=(290.0, 45.0),
        )
        self._rig_node.attach(self._ray)
        self._rig_node.attach(self._scast)
        self.root.attach(self._rig_node)

        # Drifting probe body
        self.spawn_body(
            "Drifter",
            position=(460.0, 340.0),
            shapes=[pu.CircleShape(radius=16.0, friction=0.0)],
            mass=1.0,
            gravity_scale=0.0,
            velocity=(65.0, 0.0),
        )

    def _log(self, msg: str) -> None:
        self._events_log.append(msg)
        if len(self._events_log) > 8:
            del self._events_log[0]

    def on_update(self, dt: float) -> None:
        self._time += dt
        if self._rig_node is not None:
            self._rig_node.transform.set_position(
                800.0 + math.sin(self._time * 1.2) * 55.0,
                380.0 + math.cos(self._time * 0.8) * 70.0,
            )

    def on_world_click(self, x: float, y: float, *, right: bool) -> None:
        _ = right
        self.spawn_body(
            "Ball",
            position=(x, y),
            shapes=[pu.CircleShape(radius=15.0, friction=0.0)],
            mass=1.0,
            gravity_scale=0.0,
            velocity=(85.0, 0.0),
            start_now=True,
        )

    def draw_controls(self) -> None:
        if self._area_a is not None:
            _, mon = imgui.checkbox("Area A monitoring", self._area_a.monitoring)
            self._area_a.monitoring = mon
            self._area_a_monitoring = mon
            n_bodies = len(self._area_a.get_overlapping_bodies())
            n_areas = len(self._area_a.get_overlapping_areas())
            imgui.text(f"Area A overlaps: bodies={n_bodies}, areas={n_areas}")
        if self._area_b is not None:
            _, mon_b = imgui.checkbox("Area B monitorable", self._area_b.monitorable)
            self._area_b.monitorable = mon_b
            self._area_b_monitorable = mon_b
        if self._ray is not None and self._scast is not None:
            imgui.text(f"RayCast2D colliding: {self._ray.is_colliding()}")
            imgui.text(f"ShapeCast2D colliding: {self._scast.is_colliding()}")
        imgui.separator()
        imgui.text("Recent Events:")
        for line in self._events_log:
            imgui.text_wrapped(line)
