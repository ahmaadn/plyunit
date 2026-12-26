"""21 — Live Shape Hot-Swap & Atomic Validation Scene."""

from __future__ import annotations

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene


class ShapeHotswapScene(PhysicsExampleScene):
    """Replace shapes on an active PhysicsBody and test atomic rollback."""

    default_debug_draw = True

    def build_scene(self) -> None:
        self._status = "Active shape: Box"
        self.add_box_arena(friction=0.7)
        self._actor_node, self._actor_body = self.spawn_body(
            "ShapeShifter",
            position=(780.0, 260.0),
            shapes=[pu.BoxShape(width=52.0, height=52.0, friction=0.5, elasticity=0.2)],
            mass=2.0,
        )

    def _apply_shapes(self, label: str, shapes: list[pu.PhysicsShape]) -> None:
        try:
            self._actor_body.shapes = shapes
            self.physics.sync_body_shapes(self._actor_body)
            self._actor_body.wake()
            self._status = f"Swapped to: {label}"
        except Exception as exc:
            self._status = f"Atomic rollback ({type(exc).__name__}): {exc}"

    def draw_controls(self) -> None:
        if imgui.button("Box"):
            self._apply_shapes(
                "Box",
                [pu.BoxShape(width=52.0, height=52.0, friction=0.5, elasticity=0.2)],
            )
        imgui.same_line()
        if imgui.button("Rounded"):
            self._apply_shapes(
                "Rounded Box",
                [pu.BoxShape(width=62.0, height=44.0, radius=12.0, friction=0.5)],
            )
        imgui.same_line()
        if imgui.button("Circle"):
            self._apply_shapes(
                "Circle", [pu.CircleShape(radius=30.0, friction=0.4, elasticity=0.5)]
            )
        if imgui.button("Polygon"):
            self._apply_shapes(
                "Polygon",
                [
                    pu.PolygonShape(
                        vertices=[
                            (-34.0, 22.0),
                            (34.0, 22.0),
                            (22.0, -24.0),
                            (-16.0, -28.0),
                        ],
                        friction=0.6,
                    )
                ],
            )
        imgui.same_line()
        if imgui.button("Compound"):
            self._apply_shapes(
                "Compound",
                [
                    pu.BoxShape(width=54.0, height=18.0, friction=0.6),
                    pu.CircleShape(radius=14.0, offset=(-24.0, 14.0), friction=0.5),
                    pu.CircleShape(radius=14.0, offset=(24.0, 14.0), friction=0.5),
                ],
            )
        imgui.separator()
        if imgui.button("Test Invalid Atomic Swap"):
            self._apply_shapes(
                "Invalid",
                [
                    pu.BoxShape(
                        width=40.0, height=40.0, offset=(200.0, 0.0), friction=0.0
                    ),
                    pu.CircleShape(radius=0.0, friction=0.0),
                ],
            )
        imgui.text_wrapped(self._status)
