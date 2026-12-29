"""04 — All 6 CombineRule Modes & Rotated/Kinematic One-Way Platforms."""

from __future__ import annotations

import math

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene
from plyunit.services.physics import CombineRule


class CombineRulesScene(PhysicsExampleScene):
    """Compare all 6 CombineRule modes plus a rotated kinematic one-way platform."""

    persisted_attrs = ("_plat_angle",)

    def build_scene(self) -> None:
        self._plat_angle = 25.0
        self.restore_controls()
        self._plat_node: pu.NodeUnit | None = None
        for i, rule in enumerate(CombineRule):
            x = 420.0 + i * 136.0
            self.spawn_static(
                pu.StaticBody(
                    position=(x, 420.0),
                    shapes=[
                        pu.BoxShape(
                            width=116.0,
                            height=20.0,
                            friction=0.4,
                            elasticity=0.2,
                            elasticity_combine=rule,
                        )
                    ],
                )
            )
            self.spawn_body(
                f"Ball_{rule.name}",
                position=(x, 155.0),
                shapes=[
                    pu.CircleShape(
                        radius=15.0,
                        friction=0.2,
                        elasticity=0.8,
                        elasticity_combine=rule,
                    )
                ],
                mass=1.0,
            )
            self.add_label(rule.name, x - 48.0, 110.0, font_size=11)

        # Rotated kinematic one-way platform
        self._plat_node, _ = self.spawn_body(
            "RotatedOneWay",
            position=(760.0, 560.0),
            rotation=self._plat_angle,
            body_type=pu.BodyType.KINEMATIC,
            shapes=[pu.BoxShape(width=280.0, height=18.0, friction=0.3)],
            is_one_way=True,
        )
        self.add_label(
            "Rotated Kinematic One-Way", 650.0, 488.0, color=(140, 242, 192, 240)
        )
        self._fire_one_way_pair(start_now=False)

    def _fire_one_way_pair(self, *, start_now: bool) -> None:
        ang = math.radians(self._plat_angle)
        nx, ny = math.sin(ang), -math.cos(ang)
        cx, cy = 760.0, 560.0
        self.spawn_body(
            "PassUp",
            position=(cx - nx * 90.0, cy - ny * 90.0),
            shapes=[pu.CircleShape(radius=12.0, friction=0.0)],
            mass=1.0,
            gravity_scale=0.0,
            velocity=(nx * 260.0, ny * 260.0),
            fill=(100, 225, 165, 220),
            start_now=start_now,
        )
        self.spawn_body(
            "LandDown",
            position=(cx + nx * 90.0, cy + ny * 90.0),
            shapes=[pu.CircleShape(radius=12.0, friction=0.2)],
            mass=1.0,
            gravity_scale=0.0,
            velocity=(-nx * 260.0, -ny * 260.0),
            fill=(245, 175, 86, 220),
            start_now=start_now,
        )

    def draw_controls(self) -> None:
        changed, self._plat_angle = imgui.slider_float(
            "Platform Angle", self._plat_angle, -60.0, 60.0, "%.0f deg"
        )
        if changed and self._plat_node is not None:
            self._plat_node.transform.set_rotation(self._plat_angle)
        if imgui.button("Fire One-Way Pair"):
            self._fire_one_way_pair(start_now=True)
        imgui.same_line()
        if imgui.button("Reset Balls"):
            self.app_host.reset_current()
