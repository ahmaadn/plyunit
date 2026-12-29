"""17 — move_and_collide Edge Lab Scene."""

from __future__ import annotations

import raylib as rl
from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene


class MoveAndCollideScene(PhysicsExampleScene):
    """Kinematic actor under a rotatable/scalable parent testing move_and_collide."""

    default_gravity = (0.0, 0.0)
    default_debug_draw = True
    control_hint = "WASD / Arrow keys: Move actor in world space"
    persisted_attrs = ("_parent_rot", "_parent_scale", "_speed")

    def build_scene(self) -> None:
        self._parent_rot = 30.0
        self._parent_scale = 1.0
        self._speed = 240.0
        self.restore_controls()
        self._last_hit = "none"

        self.spawn_static(
            pu.StaticBody(
                position=(960.0, 380.0),
                shapes=[pu.BoxShape(width=44.0, height=280.0, friction=0.0)],
            )
        )
        self.spawn_static(
            pu.StaticBody(
                position=(760.0, 380.0),
                shapes=[
                    pu.BoxShape(width=44.0, height=220.0, friction=0.0, is_sensor=True)
                ],
            ),
            fill=(250, 200, 60, 75),
            border=(255, 224, 96, 235),
        )
        self.add_label(
            "Sensor Wall (pass-through)", 668.0, 240.0, color=(255, 224, 96, 255)
        )
        self.add_label("Solid Wall", 926.0, 212.0)

        self._parent = pu.NodeUnit(name="TransformedParent")
        self._parent.transform.set_position(560.0, 380.0)
        self._parent.transform.set_rotation(self._parent_rot)
        self._parent.transform.set_scale(self._parent_scale, self._parent_scale)
        self.root.attach(self._parent)

        self._actor_node, self._actor_body = self.spawn_body(
            "Actor",
            position=(0.0, 0.0),
            body_type=pu.BodyType.KINEMATIC,
            shapes=[pu.CircleShape(radius=18.0, friction=0.0)],
            parent=self._parent,
            fill=(96, 208, 255, 235),
            border=(205, 242, 255, 255),
        )

    def on_update(self, dt: float) -> None:
        dx = 0.0
        dy = 0.0
        if not self.imgui.want_capture_keyboard():
            if rl.IsKeyDown(rl.KEY_D) or rl.IsKeyDown(rl.KEY_RIGHT):
                dx += 1.0
            if rl.IsKeyDown(rl.KEY_A) or rl.IsKeyDown(rl.KEY_LEFT):
                dx -= 1.0
            if rl.IsKeyDown(rl.KEY_S) or rl.IsKeyDown(rl.KEY_DOWN):
                dy += 1.0
            if rl.IsKeyDown(rl.KEY_W) or rl.IsKeyDown(rl.KEY_UP):
                dy -= 1.0
        if dx != 0.0 or dy != 0.0:
            col = self._actor_body.move_and_collide(
                dx * self._speed * dt, dy * self._speed * dt
            )
            self._last_hit = (
                f"normal=({col.normal[0]:.2f}, {col.normal[1]:.2f})"
                if col is not None
                else "clear"
            )

    def draw_controls(self) -> None:
        cr, self._parent_rot = imgui.slider_float(
            "Parent Rotation", self._parent_rot, -180.0, 180.0, "%.0f deg"
        )
        cs, self._parent_scale = imgui.slider_float(
            "Parent Scale", self._parent_scale, 0.5, 2.0, "%.2f"
        )
        if cr or cs:
            self._parent.transform.set_rotation(self._parent_rot)
            self._parent.transform.set_scale(self._parent_scale, self._parent_scale)
        _, self._speed = imgui.slider_float(
            "Move Speed", self._speed, 60.0, 500.0, "%.0f"
        )
        if imgui.button("Step +50 px X"):
            col = self._actor_body.move_and_collide(50.0, 0.0)
            self._last_hit = (
                f"normal=({col.normal[0]:.2f}, {col.normal[1]:.2f})"
                if col is not None
                else "moved +50x"
            )
        wx, wy = self._actor_node.transform.world.position
        imgui.text(f"World pos: ({wx:.1f}, {wy:.1f})")
        imgui.text(f"Last move: {self._last_hit}")
