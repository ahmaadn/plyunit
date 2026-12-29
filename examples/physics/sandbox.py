"""01 — Interactive Physics Sandbox Scene."""

from __future__ import annotations

import math
import random

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene

_LAYER_WORLD = 0
_LAYER_PLAYER = 1
_LAYER_ENEMY = 2
_LAYER_TRIGGER = 3

_BOX_COLORS = (
    (220, 72, 72, 240),
    (72, 162, 232, 240),
    (72, 206, 98, 240),
    (232, 186, 56, 240),
    (184, 92, 232, 240),
)


class SandboxScene(PhysicsExampleScene):
    """Boxes, circles, ramp, moving kinematic platform, and trigger PhysicsArea."""

    control_hint = "LMB: Spawn box | RMB: Spawn circle"
    persisted_attrs = ("_platform_speed", "_platform_amp", "_spawn_mode")

    def build_scene(self) -> None:
        self._spawn_idx = 0
        self._time = 0.0
        self._overlap_count = 0
        self._platform_speed = 1.6
        self._platform_amp = 150.0
        self._spawn_mode = 0  # 0 = box, 1 = circle
        self.restore_controls()
        self._platform_node: pu.NodeUnit | None = None
        self._platform_center_x = 750.0

        world_filter = pu.CollisionFilter(layer=1 << _LAYER_WORLD, mask=0xFFFFFFFF)
        for pos, w, h in (
            ((759.0, 678.0), 962.0, 28.0),
            ((292.0, 380.0), 28.0, 580.0),
            ((1226.0, 380.0), 28.0, 580.0),
            ((1020.0, 460.0), 150.0, 14.0),
        ):
            self.spawn_static(
                pu.StaticBody(
                    position=pos,
                    shapes=[
                        pu.BoxShape(width=w, height=h, friction=0.75, elasticity=0.15)
                    ],
                    filter=world_filter,
                )
            )

        self.spawn_static(
            pu.StaticBody(
                position=(0.0, 0.0),
                shapes=[
                    pu.SegmentShape(
                        a=(340.0, 470.0),
                        b=(620.0, 535.0),
                        radius=4.0,
                        friction=0.35,
                        elasticity=0.25,
                    )
                ],
                filter=world_filter,
            )
        )

        # Moving kinematic platform
        plat_filter = pu.CollisionFilter(layer=1 << _LAYER_WORLD, mask=0)
        self._platform_node, _ = self.spawn_body(
            "MovingPlatform",
            position=(self._platform_center_x, 345.0),
            body_type=pu.BodyType.KINEMATIC,
            shapes=[
                pu.BoxShape(
                    width=160.0, height=18.0, radius=4.0, friction=0.85, elasticity=0.1
                )
            ],
            filter=plat_filter,
            fill=(96, 152, 248, 240),
            border=(180, 214, 255, 255),
        )

        # Trigger zone (PhysicsArea)
        area_filter = pu.CollisionFilter(
            layer=1 << _LAYER_TRIGGER,
            mask=(1 << _LAYER_PLAYER) | (1 << _LAYER_ENEMY),
        )
        _, area = self.spawn_area(
            "TriggerZone",
            position=(750.0, 600.0),
            shapes=[pu.BoxShape(width=160.0, height=84.0, friction=0.0)],
            filter=area_filter,
        )
        area.on_body_entered.connect(self._on_trigger_enter)
        area.on_body_exited.connect(self._on_trigger_exit)
        self.add_label(
            "Trigger Zone (PhysicsArea)", 668.0, 540.0, color=(255, 222, 102, 240)
        )

        for i in range(6):
            self._spawn_box(420.0 + i * 75.0, 140.0 + random.uniform(-24.0, 24.0))
        for i in range(4):
            self._spawn_circle(510.0 + i * 85.0, 95.0)

    def _on_trigger_enter(self, _body: pu.PhysicsBody) -> None:
        self._overlap_count += 1

    def _on_trigger_exit(self, _body: pu.PhysicsBody) -> None:
        self._overlap_count = max(0, self._overlap_count - 1)

    def _spawn_box(self, x: float, y: float, *, start_now: bool = False) -> None:
        w = random.uniform(22.0, 40.0)
        h = random.uniform(22.0, 40.0)
        flt = pu.CollisionFilter(
            layer=1 << _LAYER_PLAYER,
            mask=(1 << _LAYER_WORLD) | (1 << _LAYER_PLAYER) | (1 << _LAYER_ENEMY),
        )
        color = _BOX_COLORS[self._spawn_idx % len(_BOX_COLORS)]
        self._spawn_idx += 1
        self.spawn_body(
            "FallingBox",
            position=(x, y),
            shapes=[
                pu.BoxShape(width=w, height=h, radius=3.0, friction=0.6, elasticity=0.3)
            ],
            mass=1.0,
            filter=flt,
            fill=color,
            border=(245, 248, 255, 220),
            angular_velocity=random.uniform(-160.0, 160.0) if start_now else None,
            start_now=start_now,
        )

    def _spawn_circle(self, x: float, y: float, *, start_now: bool = False) -> None:
        r = random.uniform(12.0, 22.0)
        flt = pu.CollisionFilter(
            layer=1 << _LAYER_ENEMY,
            mask=(1 << _LAYER_WORLD) | (1 << _LAYER_PLAYER) | (1 << _LAYER_ENEMY),
        )
        color = (
            random.randint(100, 245),
            random.randint(110, 245),
            random.randint(120, 255),
            240,
        )
        self.spawn_body(
            "FallingCircle",
            position=(x, y),
            shapes=[pu.CircleShape(radius=r, friction=0.4, elasticity=0.65)],
            mass=0.8,
            filter=flt,
            fill=color,
            border=(245, 248, 255, 220),
            angular_velocity=random.uniform(-240.0, 240.0) if start_now else None,
            start_now=start_now,
        )

    def on_update(self, dt: float) -> None:
        if self._platform_node is not None:
            self._time += dt
            new_x = (
                self._platform_center_x
                + math.sin(self._time * self._platform_speed) * self._platform_amp
            )
            self._platform_node.transform.set_position(new_x, 345.0)

    def on_world_click(self, x: float, y: float, *, right: bool) -> None:
        if right or self._spawn_mode == 1:
            self._spawn_circle(x, y, start_now=True)
        else:
            self._spawn_box(x, y, start_now=True)

    def draw_controls(self) -> None:
        imgui.text(f"Trigger overlaps: {self._overlap_count}")
        _, self._spawn_mode = imgui.radio_button("LMB Box", self._spawn_mode, 0)
        imgui.same_line()
        _, self._spawn_mode = imgui.radio_button("LMB Circle", self._spawn_mode, 1)
        if imgui.button("Drop 10 Boxes"):
            for _ in range(10):
                self._spawn_box(
                    random.uniform(380.0, 1080.0),
                    random.uniform(70.0, 160.0),
                    start_now=True,
                )
        imgui.same_line()
        if imgui.button("Drop 10 Circles"):
            for _ in range(10):
                self._spawn_circle(
                    random.uniform(380.0, 1080.0),
                    random.uniform(70.0, 160.0),
                    start_now=True,
                )
        if imgui.button("Toggle Zero-G"):
            if self.physics.gravity == (0.0, 0.0):
                self.physics.set_gravity(0.0, 900.0)
                self._grav_x, self._grav_y = 0.0, 900.0
            else:
                self.physics.set_gravity(0.0, 0.0)
                self._grav_x, self._grav_y = 0.0, 0.0
        _, self._platform_speed = imgui.slider_float(
            "Platform Speed", self._platform_speed, 0.0, 4.0, "%.2f"
        )
        _, self._platform_amp = imgui.slider_float(
            "Platform Amp", self._platform_amp, 0.0, 280.0, "%.0f"
        )
