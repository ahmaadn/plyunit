"""03 — Restitution & Friction Combine Rule Comparison Scene."""

from __future__ import annotations

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene
from plyunit.services.physics import CombineRule


class RestitutionFrictionScene(PhysicsExampleScene):
    """Side-by-side Average vs Multiply bounce lanes and friction slide lanes."""

    def build_scene(self) -> None:
        self._slide_nodes: list[tuple[str, pu.NodeUnit]] = []
        bounce_cases = (
            ("e=1.0 / 0.0 (AVG)", 450.0, 1.0, 0.0, CombineRule.AVERAGE, 0.5),
            ("e=1.0 / 0.5 (AVG)", 650.0, 1.0, 0.5, CombineRule.AVERAGE, 0.75),
            ("e=0.8 / 0.8 (AVG)", 850.0, 0.8, 0.8, CombineRule.AVERAGE, 0.8),
            ("e=1.0 / 0.0 (MUL)", 1050.0, 1.0, 0.0, CombineRule.MULTIPLY, 0.0),
        )
        for label, x, ball_e, floor_e, rule, eff in bounce_cases:
            self.spawn_static(
                pu.StaticBody(
                    position=(x, 510.0),
                    shapes=[
                        pu.BoxShape(
                            width=164.0,
                            height=22.0,
                            friction=0.5,
                            elasticity=floor_e,
                            elasticity_combine=rule,
                        )
                    ],
                )
            )
            self.spawn_body(
                label,
                position=(x, 175.0),
                shapes=[
                    pu.CircleShape(
                        radius=18.0,
                        friction=0.0,
                        elasticity=ball_e,
                        elasticity_combine=rule,
                    )
                ],
                mass=1.0,
            )
            self.add_label(label, x - 64.0, 118.0)
            self.add_label(
                f"eff e={eff:.2f}",
                x - 38.0,
                136.0,
                color=(245, 196, 78, 255) if eff == 0.0 else (110, 225, 148, 255),
            )

        for label, y, floor_f in (
            ("f=0.9 on f=0.0 (AVG=0.45)", 592.0, 0.0),
            ("f=0.9 on f=0.9 (AVG=0.90)", 668.0, 0.9),
        ):
            self.spawn_static(
                pu.StaticBody(
                    position=(800.0, y),
                    shapes=[
                        pu.BoxShape(
                            width=880.0, height=18.0, friction=floor_f, elasticity=0.0
                        )
                    ],
                )
            )
            node, _ = self.spawn_body(
                label,
                position=(410.0, y - 24.0),
                shapes=[
                    pu.BoxShape(width=28.0, height=28.0, friction=0.9, elasticity=0.0)
                ],
                mass=1.0,
                fixed_rotation=True,
                velocity=(360.0, 0.0),
            )
            self._slide_nodes.append((label, node))
            self.add_label(label, 380.0, y - 48.0, font_size=12)

    def draw_controls(self) -> None:
        if imgui.button("Re-drop / Reset Lanes"):
            self.app_host.open_example(self.meta.slug)
        for label, node in self._slide_nodes:
            dx = node.transform.world.position[0] - 410.0
            imgui.text(f"{label}: dx={dx:.1f} px")
