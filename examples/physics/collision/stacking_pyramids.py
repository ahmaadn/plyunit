"""05 — Stacking Towers & Pyramids Stability Scene."""

from __future__ import annotations

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene


class StackingPyramidsScene(PhysicsExampleScene):
    """Single-column tower and pyramid stack with live wrecking-ball throwing."""

    control_hint = "LMB: Throw heavy wrecking ball"
    persisted_attrs = ("_tower_levels", "_pyramid_rows")

    def build_scene(self) -> None:
        self._tower_levels = 16
        self._pyramid_rows = 11
        self.restore_controls()
        self.add_box_arena(friction=0.9)
        self._build_stacks()
        self.add_label("Single Tower", 472.0, 120.0)
        self.add_label("Pyramid (click to wreck)", 845.0, 120.0)

    def _build_stacks(self) -> None:
        floor_y = 684.0
        for row in range(self._tower_levels):
            y = floor_y - 10.0 - row * 20.0
            self.spawn_body(
                f"Tower_{row}",
                position=(520.0, y),
                shapes=[
                    pu.BoxShape(width=30.0, height=20.0, friction=0.8, elasticity=0.0)
                ],
                mass=1.0,
            )

        size = 22.0
        for r in range(self._pyramid_rows):
            count = self._pyramid_rows - r
            start_x = 940.0 - (count - 1) * (size + 1.0) * 0.5
            y = floor_y - size * 0.5 - r * size
            for c in range(count):
                self.spawn_body(
                    f"Pyr_{r}_{c}",
                    position=(start_x + c * (size + 1.0), y),
                    shapes=[
                        pu.BoxShape(
                            width=size, height=size, friction=0.8, elasticity=0.0
                        )
                    ],
                    mass=1.0,
                )

    def on_world_click(self, x: float, y: float, *, right: bool) -> None:
        _ = right
        vx = 380.0 if x < 740.0 else -380.0
        self.spawn_body(
            "WreckingBall",
            position=(x, y),
            shapes=[pu.CircleShape(radius=22.0, friction=0.4, elasticity=0.3)],
            mass=20.0,
            fill=(244, 102, 86, 240),
            border=(255, 200, 180, 255),
            velocity=(vx, 0.0),
            start_now=True,
        )

    def draw_controls(self) -> None:
        _, self._tower_levels = imgui.slider_int(
            "Tower Levels", self._tower_levels, 4, 30
        )
        _, self._pyramid_rows = imgui.slider_int(
            "Pyramid Rows", self._pyramid_rows, 4, 16
        )
        if imgui.button("Launch Wrecking Ball"):
            self.on_world_click(380.0, 420.0, right=False)
        imgui.same_line()
        if imgui.button("Rebuild"):
            self.app_host.reset_current()
