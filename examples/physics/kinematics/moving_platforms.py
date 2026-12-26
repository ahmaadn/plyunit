"""16 — Moving Platforms & Teleport Velocity Spike Scene."""

from __future__ import annotations

import math

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene


class MovingPlatformsScene(PhysicsExampleScene):
    """Compare smooth velocity-driven kinematic platforms vs 1-tick teleport jumps."""

    def build_scene(self) -> None:
        self._time = 0.0
        self._speed = 1.4
        self._tick = 0
        self._smooth_body: pu.PhysicsBody | None = None
        self._tele_node: pu.NodeUnit | None = None
        self._tele_body: pu.PhysicsBody | None = None

        _, self._smooth_body = self.spawn_body(
            "SmoothPlatform",
            position=(590.0, 440.0),
            body_type=pu.BodyType.KINEMATIC,
            shapes=[pu.BoxShape(width=220.0, height=22.0, friction=1.0)],
        )
        for dx in (-50.0, 0.0, 50.0):
            self.spawn_body(
                "Rider",
                position=(590.0 + dx, 390.0),
                shapes=[pu.BoxShape(width=28.0, height=28.0, friction=1.0)],
                mass=1.0,
            )

        self._tele_node, self._tele_body = self.spawn_body(
            "TeleportPlatform",
            position=(1000.0, 440.0),
            body_type=pu.BodyType.KINEMATIC,
            shapes=[pu.BoxShape(width=220.0, height=22.0, friction=1.0)],
            fill=(220, 120, 90, 225),
            border=(255, 200, 175, 255),
        )
        self.spawn_body(
            "TeleRider",
            position=(1000.0, 395.0),
            shapes=[pu.BoxShape(width=30.0, height=30.0, friction=1.0)],
            mass=1.0,
        )

        self.add_label(
            "Smooth velocity platform", 495.0, 148.0, color=(140, 232, 170, 255)
        )
        self.add_label(
            "Teleport spike platform", 910.0, 148.0, color=(248, 155, 120, 255)
        )

    def _trigger_teleport_spike(self) -> None:
        if self._tele_body is not None and self._tele_body._physics_handle is not None:
            self.physics.set_velocity(self._tele_body._physics_handle, (0.0, -2400.0))

    def on_update(self, dt: float) -> None:
        self._time += dt
        self._tick += 1
        if self._smooth_body is not None:
            self._smooth_body.velocity = (
                math.cos(self._time * self._speed) * 150.0,
                0.0,
            )
        if self._tele_body is not None and self._tele_body._physics_handle is not None:
            phase = self._tick % 110
            if phase == 0:
                self._trigger_teleport_spike()
            elif phase == 2:
                self.physics.set_body_state(
                    self._tele_body._physics_handle,
                    position=(1000.0, 440.0),
                    velocity=(0.0, 0.0),
                )
                if self._tele_node is not None:
                    self._tele_node.transform.set_position(1000.0, 440.0)

    def draw_controls(self) -> None:
        _, self._speed = imgui.slider_float(
            "Platform Speed", self._speed, 0.0, 4.0, "%.2f"
        )
        if imgui.button("Trigger Teleport Spike"):
            self._trigger_teleport_spike()
