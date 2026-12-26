"""07 — One-Way Platforms & Opt-In Ray Exclusion Scene."""

from __future__ import annotations

import math

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene
from plyunit.rendering.canvas import Canvas2D


class OneWayPlatformsScene(PhysicsExampleScene):
    """Static one-way platforms, upward volley launcher, and live RayCast2D node."""

    control_hint = "Press button or LMB to launch upward volley"
    persisted_attrs = ("_exclude_one_way",)

    def build_scene(self) -> None:
        self._exclude_one_way = False
        self.restore_controls()
        self._ray: pu.RayCast2D | None = None
        self._ray_time = 0.0

        self.spawn_static(
            pu.StaticBody(
                position=(780.0, 675.0),
                shapes=[pu.BoxShape(width=820.0, height=24.0, friction=0.6)],
            )
        )
        for y in (520.0, 380.0, 240.0):
            self.spawn_static(
                pu.StaticBody(
                    position=(780.0, y),
                    shapes=[pu.BoxShape(width=480.0, height=16.0, friction=0.6)],
                    is_one_way=True,
                )
            )
        self.add_label(
            "Green bars = static one-way platforms",
            620.0,
            118.0,
            color=(140, 242, 192, 240),
        )

        self._ray = pu.RayCast2D(
            name="OneWayProbeRay",
            target_position=(0.0, -470.0),
        )
        self._ray.transform.set_position(610.0, 650.0)
        self.root.attach(self._ray)

        probe_overlay = pu.NodeUnit(name="OneWayOptInRayOverlay")
        probe_overlay.layer = 320
        probe_overlay.draw = self._draw_opt_in_ray
        probe_overlay.enable_custom_draw()
        self.root.attach(probe_overlay)
        if self.debug_draw is not None:
            self.debug_draw.enabled = True

        self._launch_volley(start_now=False)
        self.spawn_body(
            "TopBox",
            position=(780.0, 150.0),
            shapes=[pu.BoxShape(width=30.0, height=30.0, friction=0.5)],
            mass=1.0,
        )

    def _launch_volley(self, *, start_now: bool) -> None:
        for i in range(4):
            self.spawn_body(
                f"Volley_{i}",
                position=(620.0 + i * 105.0, 620.0),
                shapes=[pu.CircleShape(radius=15.0, friction=0.3)],
                mass=1.0,
                velocity=((i - 1.5) * 30.0, -560.0 - i * 130.0),
                start_now=start_now,
            )

    def on_update(self, dt: float) -> None:
        if self._ray is not None:
            self._ray_time += dt
            self._ray.transform.set_position(
                610.0 + math.sin(self._ray_time) * 80.0, 650.0
            )

    def _draw_opt_in_ray(self, canvas: Canvas2D) -> None:
        ox = 950.0 + math.sin(self._ray_time * 0.8) * 60.0
        start = (ox, 650.0)
        end = (ox, 170.0)
        hits = self.physics.ray_cast(start, end, exclude_one_way=self._exclude_one_way)
        if hits:
            _, alpha, _ = hits[0]
            hit_pt = (start[0], start[1] + (end[1] - start[1]) * alpha)
            canvas.draw_line(
                start=start, end=hit_pt, color=(255, 90, 90, 220), thickness=2.0
            )
            canvas.draw_circle(center=hit_pt, radius=4.0, color=(255, 110, 100, 255))
        else:
            canvas.draw_line(
                start=start, end=end, color=(100, 225, 195, 220), thickness=2.0
            )
        canvas.draw_text(
            text=(
                f"ray_cast(exclude_one_way={self._exclude_one_way}): {len(hits)} hit(s)"
            ),
            pos=(ox - 120.0, 146.0),
            font_size=12,
            color=(215, 232, 248, 255),
        )

    def on_world_click(self, x: float, y: float, *, right: bool) -> None:
        _ = right
        self.spawn_body(
            "Jumper",
            position=(x, y),
            shapes=[pu.CircleShape(radius=14.0, friction=0.3)],
            mass=1.0,
            velocity=(0.0, -720.0),
            start_now=True,
        )

    def draw_controls(self) -> None:
        if imgui.button("Launch Volley"):
            self._launch_volley(start_now=True)
        _, self._exclude_one_way = imgui.checkbox(
            "Probe exclude_one_way", self._exclude_one_way
        )
        if self._ray is not None:
            imgui.text(f"RayCast2D colliding: {self._ray.is_colliding()}")
