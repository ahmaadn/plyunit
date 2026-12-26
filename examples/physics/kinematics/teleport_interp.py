"""19 — Teleport, ±180° Wraparound & Dynamic Child Sync Scene."""

from __future__ import annotations

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene
from plyunit.rendering.canvas import Canvas2D


class TeleportInterpScene(PhysicsExampleScene):
    """Dynamic parent with child node, ±180° wraparound, and teleport probe."""

    control_hint = "LMB: Teleport spinning box"
    persisted_attrs = ("_spin_speed",)

    def build_scene(self) -> None:
        self.add_box_arena(friction=0.6)
        self._spin_speed = 90.0
        self.restore_controls()

        self._parent_node, self._parent_body = self.spawn_body(
            "SpinParent",
            position=(780.0, 260.0),
            rotation=170.0,
            shapes=[
                pu.BoxShape(
                    width=72.0, height=34.0, radius=6.0, friction=0.5, elasticity=0.4
                )
            ],
            mass=1.5,
            angular_velocity=self._spin_speed,
            fill=(82, 198, 128, 225),
            border=(185, 250, 205, 255),
        )
        # Child node must follow dynamic parent seamlessly via TransformStore
        self._child_node = pu.NodeUnit(name="AttachedChild")
        self._child_node.layer = 130
        self._child_node.transform.set_position(56.0, 0.0)
        self._child_node.draw = self._draw_child
        self._child_node.enable_custom_draw()
        self._parent_node.attach(self._child_node)

        self.add_label(
            "Red orbiting node is a child NodeUnit of the spinning box", 560.0, 118.0
        )

    def _draw_child(self, canvas: Canvas2D) -> None:
        world = self._child_node.world_transform_lerp()
        canvas.draw_circle(center=world.position, radius=11.0, color=(244, 96, 86, 245))
        canvas.draw_circle(
            center=world.position,
            radius=11.0,
            border_color=(255, 215, 210, 255),
            outline_only=True,
            thickness=1.5,
        )

    def on_world_click(self, x: float, y: float, *, right: bool) -> None:
        _ = right
        if self._parent_body._physics_handle is not None:
            self.physics.set_body_state(
                self._parent_body._physics_handle,
                position=(x, y),
                velocity=(0.0, 0.0),
            )
            self._parent_node.transform.set_position(x, y)

    def draw_controls(self) -> None:
        changed, self._spin_speed = imgui.slider_float(
            "Spin Speed (deg/s)", self._spin_speed, -720.0, 720.0, "%.0f"
        )
        if changed:
            self._parent_body.angular_velocity = self._spin_speed
        if imgui.button("Cross 180 deg Boundary"):
            if self._parent_body._physics_handle is not None:
                self.physics.set_body_state(
                    self._parent_body._physics_handle,
                    rotation=178.0,
                )
            self._parent_body.angular_velocity = 120.0
        px, py = self._parent_node.transform.world.position
        cx, cy = self._child_node.transform.world.position
        prot = self._parent_node.transform.world.rotation
        imgui.text(f"Parent: ({px:.1f}, {py:.1f}) rot={prot:.1f}")
        imgui.text(f"Child:  ({cx:.1f}, {cy:.1f})")
