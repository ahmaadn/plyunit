"""13 — Pin Joint Pendulums Scene."""

from __future__ import annotations

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene


class PinPendulumsScene(PhysicsExampleScene):
    """1-link, 2-link, and adjustable N-link pin joint pendulums."""

    persisted_attrs = ("_n_links",)

    def build_scene(self) -> None:
        self._n_links = 10
        self.restore_controls()
        self._build_pendulum(480.0, 220.0, 1, 92.0)
        self._build_pendulum(720.0, 220.0, 2, 74.0)
        self._build_pendulum(960.0, 200.0, self._n_links, 28.0)
        self.add_label("1-link", 458.0, 184.0)
        self.add_label("2-link", 698.0, 184.0)
        self.add_label(f"{self._n_links}-link chain", 915.0, 164.0)

    def _build_pendulum(
        self, pivot_x: float, pivot_y: float, links: int, seg_len: float
    ) -> None:
        prev_node, prev_body = self.spawn_body(
            "Pivot",
            position=(pivot_x, pivot_y),
            body_type=pu.BodyType.KINEMATIC,
            shapes=[pu.CircleShape(radius=6.0, friction=0.0)],
            show_sleep=False,
        )
        for i in range(links):
            bob_node, bob_body = self.spawn_body(
                f"Bob_{i}",
                position=(pivot_x + (i + 1) * seg_len, pivot_y),
                shapes=[pu.CircleShape(radius=12.0, friction=0.0)],
                mass=1.0,
                linear_damping=0.0,
                angular_damping=0.0,
            )
            self.add_pin_joint(
                prev_node,
                prev_body,
                bob_node,
                bob_body,
                anchor_a=(0.0, 0.0),
                anchor_b=(-seg_len, 0.0),
            )
            prev_node, prev_body = bob_node, bob_body

    def draw_controls(self) -> None:
        _, self._n_links = imgui.slider_int("Chain Links", self._n_links, 3, 24)
        if imgui.button("Rebuild Pendulums"):
            self.app_host.reset_current()
