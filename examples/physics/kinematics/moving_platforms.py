"""16 — Moving Platforms & Teleport Velocity Spike Scene."""

from __future__ import annotations

import math

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene


class MovingPlatformsScene(PhysicsExampleScene):
    """Compare smooth velocity-driven kinematic platforms vs 1-tick teleport jumps."""

    persisted_attrs = ("_speed",)

    def build_scene(self) -> None:
        self._time = 0.0
        self._speed = 1.4
        self.restore_controls()
        self._tick = 0
        self._smooth_node: pu.NodeUnit | None = None
        self._smooth_body: pu.PhysicsBody | None = None
        self._tele_node: pu.NodeUnit | None = None
        self._tele_body: pu.PhysicsBody | None = None
        self._spike_timer = 0

        self._smooth_node, self._smooth_body = self.spawn_body(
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
            position=(900.0, 440.0),
            body_type=pu.BodyType.KINEMATIC,
            shapes=[pu.BoxShape(width=220.0, height=22.0, friction=1.0)],
            fill=(220, 120, 90, 225),
            border=(255, 200, 175, 255),
        )
        self.spawn_body(
            "TeleRider",
            position=(900.0, 395.0),
            shapes=[pu.BoxShape(width=30.0, height=30.0, friction=1.0)],
            mass=1.0,
        )

        self.add_label(
            "Smooth velocity platform", 495.0, 148.0, color=(140, 232, 170, 255)
        )
        self.add_label(
            "Teleport spike platform", 810.0, 148.0, color=(248, 155, 120, 255)
        )

    def _trigger_teleport_spike(self) -> None:
        if self._tele_node is not None:
            # 1-tick 45px upward jump -> sync_bound_kinematics computes linvel = dx/dt
            self._tele_node.transform.set_position(900.0, 395.0)
            self._spike_timer = 2

    def on_update(self, dt: float) -> None:
        self._time += dt
        self._tick += 1
        if self._smooth_node is not None:
            new_x = 590.0 + math.sin(self._time * self._speed) * 100.0
            self._smooth_node.transform.set_position(new_x, 440.0)
        if self._spike_timer > 0:
            self._spike_timer -= 1
            if (
                self._spike_timer == 0
                and self._tele_node is not None
                and self._tele_body is not None
            ):
                self._tele_node.transform.set_position(900.0, 440.0)
                if self._tele_body._physics_handle is not None:
                    self.physics.set_body_state(
                        self._tele_body._physics_handle,
                        position=(900.0, 440.0),
                        velocity=(0.0, 0.0),
                    )
        elif self._tick % 120 == 0:
            self._trigger_teleport_spike()

    def draw_controls(self) -> None:
        _, self._speed = imgui.slider_float(
            "Platform Speed", self._speed, 0.0, 4.0, "%.2f"
        )
        if imgui.button("Trigger Teleport Spike"):
            self._trigger_teleport_spike()
