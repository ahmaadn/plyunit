"""02 — Shapes Gallery Scene (Circle, Box, rounded Box, Segment, Polygon, Compound)."""

from __future__ import annotations

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene


class ShapesGalleryScene(PhysicsExampleScene):
    """Showcases all supported physics shapes built with NodeUnit + PhysicsBody."""

    control_hint = "LMB: Spawn compound | RMB: Spawn polygon"

    def build_scene(self) -> None:
        self._stack_count = 1
        self._spawn_gallery()

    def _spawn_gallery(self) -> None:
        self.add_box_arena(friction=0.7, elasticity=0.2)
        self.spawn_static(
            pu.StaticBody(
                position=(0.0, 0.0),
                shapes=[
                    pu.SegmentShape(
                        a=(380.0, 470.0), b=(620.0, 545.0), radius=4.0, friction=0.4
                    ),
                    pu.SegmentShape(
                        a=(1180.0, 460.0), b=(900.0, 540.0), radius=4.0, friction=0.4
                    ),
                ],
            )
        )
        labels = (
            (415.0, "Circle"),
            (555.0, "Box"),
            (690.0, "RoundedBox"),
            (850.0, "Segment"),
            (995.0, "Polygon"),
            (1125.0, "Compound"),
        )
        for lx, txt in labels:
            self.add_label(txt, lx, 118.0)

        for i in range(self._stack_count):
            dy = i * 48.0
            self.spawn_body(
                "Circle",
                position=(435.0, 220.0 - dy),
                shapes=[pu.CircleShape(radius=18.0, friction=0.5, elasticity=0.25)],
                mass=1.0,
            )
            self.spawn_body(
                "Box",
                position=(570.0, 220.0 - dy),
                rotation=12.0,
                shapes=[
                    pu.BoxShape(width=34.0, height=28.0, friction=0.6, elasticity=0.1)
                ],
                mass=1.0,
            )
            self.spawn_body(
                "RoundedBox",
                position=(725.0, 220.0 - dy),
                shapes=[
                    pu.BoxShape(
                        width=36.0,
                        height=36.0,
                        radius=7.0,
                        friction=0.5,
                        elasticity=0.2,
                    )
                ],
                mass=1.0,
            )
            self.spawn_body(
                "SegmentBody",
                position=(880.0, 220.0 - dy),
                rotation=25.0,
                shapes=[
                    pu.SegmentShape(
                        a=(-26.0, 0.0), b=(26.0, 0.0), radius=5.0, friction=0.5
                    )
                ],
                mass=1.0,
            )
            self.spawn_body(
                "Polygon",
                position=(1020.0, 220.0 - dy),
                shapes=[
                    pu.PolygonShape(
                        vertices=[
                            (-22.0, 14.0),
                            (22.0, 14.0),
                            (14.0, -18.0),
                            (-8.0, -22.0),
                        ],
                        friction=0.6,
                    )
                ],
                mass=1.2,
            )
            self.spawn_body(
                "Compound",
                position=(1155.0, 220.0 - dy),
                shapes=[
                    pu.BoxShape(
                        width=36.0, height=14.0, offset=(0.0, 0.0), friction=0.6
                    ),
                    pu.CircleShape(radius=10.0, offset=(-18.0, 10.0), friction=0.5),
                    pu.CircleShape(radius=10.0, offset=(18.0, 10.0), friction=0.5),
                ],
                mass=1.8,
            )

    def on_world_click(self, x: float, y: float, *, right: bool) -> None:
        if right:
            self.spawn_body(
                "Polygon",
                position=(x, y),
                shapes=[
                    pu.PolygonShape(
                        vertices=[
                            (-18.0, 12.0),
                            (18.0, 12.0),
                            (10.0, -16.0),
                            (-12.0, -14.0),
                        ],
                        friction=0.5,
                    )
                ],
                mass=1.0,
                start_now=True,
            )
        else:
            self.spawn_body(
                "Compound",
                position=(x, y),
                shapes=[
                    pu.BoxShape(width=32.0, height=12.0, friction=0.6),
                    pu.CircleShape(radius=9.0, offset=(-16.0, 9.0), friction=0.5),
                    pu.CircleShape(radius=9.0, offset=(16.0, 9.0), friction=0.5),
                ],
                mass=1.5,
                start_now=True,
            )

    def draw_controls(self) -> None:
        if imgui.button("Spawn Row"):
            self._stack_count += 1
            for kind, x in (
                ("circle", 435.0),
                ("box", 570.0),
                ("rounded", 725.0),
                ("poly", 1020.0),
                ("compound", 1155.0),
            ):
                if kind == "circle":
                    shapes: list[pu.PhysicsShape] = [
                        pu.CircleShape(radius=16.0, friction=0.5, elasticity=0.25)
                    ]
                elif kind == "box":
                    shapes = [pu.BoxShape(width=30.0, height=26.0, friction=0.6)]
                elif kind == "rounded":
                    shapes = [
                        pu.BoxShape(width=32.0, height=32.0, radius=6.0, friction=0.5)
                    ]
                elif kind == "poly":
                    shapes = [
                        pu.PolygonShape(
                            vertices=[
                                (-18.0, 12.0),
                                (18.0, 12.0),
                                (10.0, -16.0),
                                (-10.0, -14.0),
                            ],
                            friction=0.6,
                        )
                    ]
                else:
                    shapes = [
                        pu.BoxShape(width=30.0, height=12.0, friction=0.6),
                        pu.CircleShape(radius=8.0, offset=(-15.0, 8.0), friction=0.5),
                        pu.CircleShape(radius=8.0, offset=(15.0, 8.0), friction=0.5),
                    ]
                self.spawn_body(
                    kind, position=(x, 150.0), shapes=shapes, mass=1.0, start_now=True
                )
