"""08 — High-Speed Tunneling Sweep Scene."""

from __future__ import annotations

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene

_SPEEDS = (800.0, 1600.0, 3200.0, 6000.0, 10000.0, 20000.0, 50000.0)


class TunnelingScene(PhysicsExampleScene):
    """Fire high-speed bullets at an adjustable thin static wall."""

    default_gravity = (0.0, 0.0)
    persisted_attrs = ("_wall_width",)

    def build_scene(self) -> None:
        self._wall_width = 4.0
        self.restore_controls()
        self._wall_node: pu.NodeUnit | None = None
        self._wall_static: pu.StaticBody | None = None
        self._bullets: list[tuple[float, pu.NodeUnit, pu.PhysicsBody, float]] = []
        self._build_wall()

        for i, speed in enumerate(_SPEEDS):
            y = 145.0 + i * 74.0
            node, body = self.spawn_body(
                f"Bullet_{int(speed)}",
                position=(400.0, y),
                shapes=[pu.CircleShape(radius=5.0, friction=0.0, elasticity=0.0)],
                mass=1.0,
                gravity_scale=0.0,
                velocity=(speed, 0.0),
                fill=(100, 220, 255, 240),
            )
            self._bullets.append((speed, node, body, y))
            self.add_label(
                f"{speed:6.0f} px/s ({speed / 60.0:5.1f} px/step)",
                920.0,
                y - 8.0,
                font_size=12,
            )

    def _build_wall(self) -> None:
        if self._wall_static is not None:
            self.physics.remove_static(self._wall_static.id)
        if self._wall_node is not None:
            self._wall_node.destroy()
        self._wall_static = pu.StaticBody(
            position=(880.0, 370.0),
            shapes=[pu.BoxShape(width=self._wall_width, height=560.0, friction=0.0)],
        )
        self._wall_node = self.spawn_static(self._wall_static, name="ThinWall")

    def _refire(self) -> None:
        for speed, node, body, y in self._bullets:
            if body._physics_handle is not None:
                self.physics.set_body_state(
                    body._physics_handle,
                    position=(400.0, y),
                    velocity=(speed, 0.0),
                )
            node.transform.set_position(400.0, y)

    def draw_controls(self) -> None:
        changed, self._wall_width = imgui.slider_float(
            "Wall Width", self._wall_width, 0.5, 24.0, "%.1f px"
        )
        if changed:
            self._build_wall()
            self._refire()
        if imgui.button("Re-fire Volley"):
            self._refire()
        for speed, node, _, _ in self._bullets:
            tunneled = node.transform.world.position[0] > 900.0
            status = "TUNNELED" if tunneled else "STOPPED/FLYING"
            color = (
                imgui.ImVec4(0.95, 0.35, 0.32, 1.0)
                if tunneled
                else imgui.ImVec4(0.45, 0.9, 0.55, 1.0)
            )
            imgui.text_colored(color, f"{speed:6.0f} px/s: {status}")
