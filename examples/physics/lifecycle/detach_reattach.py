"""20 — Detach / Reattach Preserving Handle, Velocity & Joint Scene."""

from __future__ import annotations

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene


class DetachReattachScene(PhysicsExampleScene):
    """Detach and reattach a jointed PhysicsBody NodeUnit live without losing state."""

    default_gravity = (0.0, 900.0)

    def build_scene(self) -> None:
        self._attached = True
        self._saved_handle: int | None = None

        anchor_n, anchor_b = self.spawn_body(
            "Anchor",
            position=(780.0, 220.0),
            body_type=pu.BodyType.KINEMATIC,
            shapes=[pu.CircleShape(radius=10.0, friction=0.0)],
            show_sleep=False,
        )
        self._bob_node, self._bob_body = self.spawn_body(
            "PendulumBob",
            position=(960.0, 220.0),
            shapes=[pu.CircleShape(radius=22.0, friction=0.2)],
            mass=1.5,
            linear_damping=0.0,
            fill=(82, 206, 132, 235),
            border=(185, 250, 210, 255),
        )
        self.add_pin_joint(
            anchor_n, anchor_b, self._bob_node, self._bob_body, anchor_b=(-180.0, 0.0)
        )

        self.spawn_body(
            "ReferenceBox",
            position=(540.0, 280.0),
            body_type=pu.BodyType.KINEMATIC,
            shapes=[pu.BoxShape(width=44.0, height=44.0, friction=0.0)],
            fill=(160, 120, 235, 220),
            border=(215, 195, 255, 255),
        )
        self.add_label(
            "Detach pauses simulation while preserving handle & joint", 560.0, 118.0
        )

    def on_physics_ready(self) -> None:
        if self._bob_body._physics_handle is not None:
            self._saved_handle = int(self._bob_body._physics_handle)

    def _toggle_detach(self) -> None:
        if self._attached:
            self.root.detach(self._bob_node)
            self._attached = False
        else:
            self.root.attach(self._bob_node)
            self._attached = True

    def draw_controls(self) -> None:
        label = "Detach Bob from Scene" if self._attached else "Reattach Bob to Scene"
        if imgui.button(label):
            self._toggle_detach()
        cur_handle = (
            int(self._bob_body._physics_handle)
            if self._bob_body._physics_handle is not None
            else None
        )
        vx, vy = self._bob_body.velocity
        imgui.text(f"Attached: {self._attached}")
        imgui.text(f"Handle: {cur_handle} (initial: {self._saved_handle})")
        imgui.text(f"Velocity: ({vx:.1f}, {vy:.1f})")
