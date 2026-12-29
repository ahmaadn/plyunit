"""18 — move_and_slide Slopes & V-Crevice Scene."""

from __future__ import annotations

import raylib as rl
from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene


class MoveAndSlideScene(PhysicsExampleScene):
    """Kinematic actor patrolling or driven manually across slopes and a V-crevice."""

    default_gravity = (0.0, 0.0)
    control_hint = "A/D or Arrows to steer (when auto-patrol off)"
    persisted_attrs = ("_auto_patrol", "_floor_max_angle")

    def build_scene(self) -> None:
        self._auto_patrol = True
        self._floor_max_angle = 45.0
        self.restore_controls()
        self._vx = 190.0

        self.spawn_static(
            pu.StaticBody(
                position=(0.0, 0.0),
                shapes=[
                    pu.SegmentShape(
                        a=(380.0, 540.0), b=(610.0, 540.0), radius=4.0, friction=0.0
                    ),
                    pu.SegmentShape(
                        a=(610.0, 540.0), b=(830.0, 415.0), radius=4.0, friction=0.0
                    ),
                    pu.SegmentShape(
                        a=(830.0, 415.0), b=(1020.0, 580.0), radius=4.0, friction=0.0
                    ),
                    pu.SegmentShape(
                        a=(1020.0, 580.0), b=(1210.0, 415.0), radius=4.0, friction=0.0
                    ),
                ],
            )
        )
        self._player_node, self._player_body = self.spawn_body(
            "Slider",
            position=(440.0, 460.0),
            body_type=pu.BodyType.KINEMATIC,
            shapes=[pu.CircleShape(radius=16.0, friction=0.0)],
            fill=(88, 212, 138, 235),
            border=(195, 250, 215, 255),
        )

    def on_update(self, dt: float) -> None:
        px = self._player_node.transform.world.position[0]
        if self._auto_patrol:
            if px > 1170.0:
                self._vx = -190.0
            elif px < 420.0:
                self._vx = 190.0
            vx = self._vx
        elif not self.imgui.want_capture_keyboard():
            vx = 0.0
            if rl.IsKeyDown(rl.KEY_D) or rl.IsKeyDown(rl.KEY_RIGHT):
                vx += 220.0
            if rl.IsKeyDown(rl.KEY_A) or rl.IsKeyDown(rl.KEY_LEFT):
                vx -= 220.0
        else:
            vx = 0.0
        self._player_body.move_and_slide(
            (vx, 220.0),
            dt,
            up_direction=(0.0, -1.0),
            floor_max_angle_deg=self._floor_max_angle,
        )

    def draw_controls(self) -> None:
        _, self._auto_patrol = imgui.checkbox("Auto Patrol", self._auto_patrol)
        _, self._floor_max_angle = imgui.slider_float(
            "floor_max_angle_deg", self._floor_max_angle, 5.0, 120.0, "%.0f deg"
        )
        imgui.text(
            f"on_floor={self._player_body.is_on_floor()} | "
            f"on_wall={self._player_body.is_on_wall()} | "
            f"on_ceiling={self._player_body.is_on_ceiling()}"
        )
