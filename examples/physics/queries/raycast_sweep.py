"""10 — Sweeping Ray Cast & Witness Point Comparison Scene."""

from __future__ import annotations

import math

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene
from plyunit.rendering.canvas import Canvas2D


class RaycastSweepScene(PhysicsExampleScene):
    """Rotating ray fan comparing swept ray_cast center vs ray_cast_detailed witness."""

    default_gravity = (0.0, 0.0)
    control_hint = "LMB: Move ray origin"
    persisted_attrs = ("_ray_radius", "_ray_count", "_sweep_speed", "_show_witness")

    def build_scene(self) -> None:
        self._origin = (760.0, 380.0)
        self._angle = 0.0
        self._ray_count = 18
        self._ray_radius = 12.0
        self._sweep_speed = 0.45
        self._show_witness = True
        self.restore_controls()

        for pos, size in (
            ((620.0, 240.0), (110.0, 70.0)),
            ((950.0, 260.0), (70.0, 140.0)),
            ((940.0, 520.0), (180.0, 48.0)),
            ((590.0, 520.0), (140.0, 54.0)),
        ):
            self.spawn_static(
                pu.StaticBody(
                    position=pos,
                    shapes=[pu.BoxShape(width=size[0], height=size[1], friction=0.0)],
                )
            )

        overlay = pu.NodeUnit(name="RayFanOverlay")
        overlay.layer = 320
        overlay.draw = self._draw_rays
        overlay.enable_custom_draw()
        self.root.attach(overlay)

    def on_update(self, dt: float) -> None:
        self._angle += dt * self._sweep_speed

    def on_world_click(self, x: float, y: float, *, right: bool) -> None:
        _ = right
        self._origin = (x, y)

    def _draw_rays(self, canvas: Canvas2D) -> None:
        ox, oy = self._origin
        for i in range(self._ray_count):
            ang = self._angle + (i / max(1, self._ray_count)) * math.tau
            ex = ox + math.cos(ang) * 560.0
            ey = oy + math.sin(ang) * 560.0
            hits = self.physics.ray_cast_detailed(
                (ox, oy), (ex, ey), radius=self._ray_radius
            )
            if hits:
                _, alpha, witness, normal = hits[0]
                cx = ox + (ex - ox) * alpha
                cy = oy + (ey - oy) * alpha
                canvas.draw_line(
                    start=(ox, oy),
                    end=(cx, cy),
                    color=(255, 110, 95, 200),
                    thickness=1.8,
                )
                if self._ray_radius > 0.0:
                    canvas.draw_circle(
                        center=(cx, cy),
                        radius=self._ray_radius,
                        color=(255, 196, 78, 55),
                    )
                if self._show_witness:
                    canvas.draw_circle(
                        center=witness, radius=4.0, color=(90, 240, 150, 255)
                    )
                    canvas.draw_line(
                        start=witness,
                        end=(
                            witness[0] + normal[0] * 18.0,
                            witness[1] + normal[1] * 18.0,
                        ),
                        color=(110, 235, 255, 240),
                        thickness=2.0,
                    )
            else:
                canvas.draw_line(
                    start=(ox, oy),
                    end=(ex, ey),
                    color=(90, 220, 175, 110),
                    thickness=1.2,
                )
        canvas.draw_circle(center=self._origin, radius=5.0, color=(255, 255, 255, 240))

    def draw_controls(self) -> None:
        _, self._ray_radius = imgui.slider_float(
            "Ray Radius", self._ray_radius, 0.0, 28.0, "%.1f px"
        )
        _, self._ray_count = imgui.slider_int("Ray Count", self._ray_count, 4, 48)
        _, self._sweep_speed = imgui.slider_float(
            "Sweep Speed", self._sweep_speed, 0.0, 2.0, "%.2f"
        )
        _, self._show_witness = imgui.checkbox(
            "Show witness1 + normal", self._show_witness
        )
