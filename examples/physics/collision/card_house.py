"""24 — House of Cards Stability Scene."""

from __future__ import annotations

import math

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import (
    SIDEBAR_WIDTH,
    WORLD_HEIGHT,
    WORLD_WIDTH,
    PhysicsExampleScene,
)
from plyunit.rendering.canvas import Canvas2D

_CARD_FILL = (178, 206, 240, 235)
_CARD_BORDER = (222, 236, 255, 255)
_GROUND_FILL = (88, 198, 166, 255)
_GROUND_BORDER = (165, 235, 212, 255)
_GRID_COLOR = (34, 42, 60, 255)


class CardHouseScene(PhysicsExampleScene):
    """Classic multi-level House of Cards stability and collapse demo."""

    default_iterations = 8
    control_hint = "LMB: Throw ball at card house"
    persisted_attrs = (
        "_levels",
        "_tilt_deg",
        "_card_length",
        "_card_thickness",
        "_card_friction",
        "_ball_speed",
    )

    def build_scene(self) -> None:
        self._levels = 5
        self._tilt_deg = 25.0
        self._card_length = 82.0
        self._card_thickness = 3.5
        self._card_friction = 0.75
        self._ball_speed = 540.0
        self.restore_controls()

        self._card_count = 0
        self._floor_y = 636.0
        self._center_x = 760.0

        grid_node = pu.NodeUnit(name="BackgroundGrid")
        grid_node.layer = 10
        grid_node.draw = self._draw_grid
        grid_node.enable_custom_draw()
        self.root.attach(grid_node)

        # Wide flat ground plane + side stop walls far out to keep cards visible
        floor_w = WORLD_WIDTH - SIDEBAR_WIDTH + 400.0
        self.spawn_static(
            pu.StaticBody(
                position=(self._center_x, self._floor_y + 44.0),
                shapes=[
                    pu.BoxShape(
                        width=floor_w,
                        height=88.0,
                        friction=self._card_friction,
                        elasticity=0.0,
                    )
                ],
            ),
            name="CardHouseGround",
            fill=_GROUND_FILL,
            border=_GROUND_BORDER,
        )

        self._build_house()

    def _draw_grid(self, canvas: Canvas2D) -> None:
        step = 48.0
        x = SIDEBAR_WIDTH
        while x <= WORLD_WIDTH:
            canvas.draw_line(
                start=(x, 0.0),
                end=(x, self._floor_y),
                color=_GRID_COLOR,
                thickness=1.0,
            )
            x += step
        y = 0.0
        while y <= self._floor_y:
            canvas.draw_line(
                start=(SIDEBAR_WIDTH, y),
                end=(WORLD_WIDTH, y),
                color=_GRID_COLOR,
                thickness=1.0,
            )
            y += step

    def _build_house(self) -> None:
        length = self._card_length
        thickness = self._card_thickness
        hl = length * 0.5
        ht = thickness * 0.5
        theta = math.radians(self._tilt_deg)
        sin_t = math.sin(theta)
        cos_t = math.cos(theta)

        # Exact vertical half-extent of a rotated BoxShape(thickness, length)
        half_y = hl * cos_t + ht * sin_t
        # Horizontal offset from tent peak to each leg center (tiny gap avoids overlap)
        leg_dx = hl * sin_t + ht * cos_t + 0.4
        # Full tent base width is ~4 * leg_dx, so adjacent bottom feet just clear each other
        peak_spacing = leg_dx * 4.0 + 1.5
        # Row-to-row pitch: tilted card height + horizontal bridge thickness
        bridge_gap = 0.25
        level_height = half_y * 2.0 + thickness + bridge_gap * 2.0

        self._card_count = 0
        for row in range(self._levels):
            tents = self._levels - row
            row_base_y = self._floor_y - row * level_height
            card_cy = row_base_y - half_y - 0.2
            tent_top_y = card_cy - half_y
            row_start_x = self._center_x - (tents - 1) * peak_spacing * 0.5

            for i in range(tents):
                peak_x = row_start_x + i * peak_spacing
                # Left leg (leans right: +tilt_deg)
                self.spawn_body(
                    f"Card_r{row}_t{i}_L",
                    position=(peak_x - leg_dx, card_cy),
                    rotation=self._tilt_deg,
                    shapes=[
                        pu.BoxShape(
                            width=thickness,
                            height=length,
                            friction=self._card_friction,
                            elasticity=0.0,
                        )
                    ],
                    mass=0.5,
                    linear_damping=0.05,
                    angular_damping=0.05,
                    fill=_CARD_FILL,
                    border=_CARD_BORDER,
                    show_sleep=False,
                )
                # Right leg (leans left: -tilt_deg)
                self.spawn_body(
                    f"Card_r{row}_t{i}_R",
                    position=(peak_x + leg_dx, card_cy),
                    rotation=-self._tilt_deg,
                    shapes=[
                        pu.BoxShape(
                            width=thickness,
                            height=length,
                            friction=self._card_friction,
                            elasticity=0.0,
                        )
                    ],
                    mass=0.5,
                    linear_damping=0.05,
                    angular_damping=0.05,
                    fill=_CARD_FILL,
                    border=_CARD_BORDER,
                    show_sleep=False,
                )
                self._card_count += 2

            # Horizontal bridge cards connecting adjacent peaks on this row
            bridge_y = tent_top_y - ht - bridge_gap
            bridge_len = max(thickness * 2.0, peak_spacing - 1.0)
            for i in range(tents - 1):
                bx = row_start_x + (i + 0.5) * peak_spacing
                self.spawn_body(
                    f"Card_r{row}_b{i}",
                    position=(bx, bridge_y),
                    shapes=[
                        pu.BoxShape(
                            width=bridge_len,
                            height=thickness,
                            friction=self._card_friction,
                            elasticity=0.0,
                        )
                    ],
                    mass=0.5,
                    linear_damping=0.05,
                    angular_damping=0.05,
                    fill=_CARD_FILL,
                    border=_CARD_BORDER,
                    show_sleep=False,
                )
                self._card_count += 1

    def _throw_ball(self, x: float, y: float) -> None:
        dx = self._center_x - x
        dy = (self._floor_y - self._levels * 36.0) - y
        dist = math.hypot(dx, dy)
        if dist < 1e-3:
            vx, vy = self._ball_speed, 0.0
        else:
            vx = (dx / dist) * self._ball_speed
            vy = (dy / dist) * self._ball_speed
        self.spawn_body(
            "ImpactBall",
            position=(x, y),
            shapes=[pu.CircleShape(radius=14.0, friction=0.4, elasticity=0.35)],
            mass=4.0,
            fill=(244, 102, 86, 240),
            border=(255, 210, 195, 255),
            velocity=(vx, vy),
            start_now=True,
        )

    def on_world_click(self, x: float, y: float, *, right: bool) -> None:
        _ = right
        self._throw_ball(x, y)

    def draw_controls(self) -> None:
        imgui.text(f"Cards: {self._card_count}")
        _, self._levels = imgui.slider_int("Levels", self._levels, 2, 8)
        _, self._tilt_deg = imgui.slider_float(
            "Tilt Angle", self._tilt_deg, 15.0, 38.0, "%.0f deg"
        )
        _, self._card_length = imgui.slider_float(
            "Card Length", self._card_length, 48.0, 110.0, "%.0f px"
        )
        _, self._card_thickness = imgui.slider_float(
            "Thickness", self._card_thickness, 2.0, 8.0, "%.1f px"
        )
        _, self._card_friction = imgui.slider_float(
            "Friction", self._card_friction, 0.1, 1.5, "%.2f"
        )
        _, self._ball_speed = imgui.slider_float(
            "Ball Speed", self._ball_speed, 150.0, 1200.0, "%.0f"
        )
        if imgui.button("Throw Ball"):
            self._throw_ball(400.0, 420.0)
        imgui.same_line()
        if imgui.button("Rebuild"):
            self.app_host.reset_current()
