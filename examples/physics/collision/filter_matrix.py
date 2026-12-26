"""06 — Collision Filter & Group Matrix Scene."""

from __future__ import annotations

from dataclasses import dataclass

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene


@dataclass(frozen=True, slots=True)
class _FilterLane:
    name: str
    a: pu.CollisionFilter
    b: pu.CollisionFilter
    expected: bool


_LANES: tuple[_FilterLane, ...] = (
    _FilterLane(
        "OR one-way mask",
        pu.CollisionFilter(layer=1 << 1, mask=1 << 2, group=0),
        pu.CollisionFilter(layer=1 << 2, mask=0, group=0),
        True,
    ),
    _FilterLane(
        "Disjoint masks",
        pu.CollisionFilter(layer=1 << 1, mask=1 << 1, group=0),
        pu.CollisionFilter(layer=1 << 2, mask=1 << 2, group=0),
        False,
    ),
    _FilterLane(
        "Bit 31 match",
        pu.CollisionFilter(layer=1 << 31, mask=1 << 31, group=0),
        pu.CollisionFilter(layer=1 << 31, mask=0, group=0),
        True,
    ),
    _FilterLane(
        "Same group=1",
        pu.CollisionFilter(layer=1, mask=1, group=1),
        pu.CollisionFilter(layer=1, mask=1, group=1),
        False,
    ),
)


class FilterMatrixScene(PhysicsExampleScene):
    """Visualizes OR layer/mask collision filtering and same-group exclusion."""

    default_gravity = (0.0, 500.0)

    def build_scene(self) -> None:
        spacing = 820.0 / len(_LANES)
        for i, lane in enumerate(_LANES):
            cx = 390.0 + spacing * i + spacing * 0.5
            self.spawn_static(
                pu.StaticBody(
                    position=(cx, 470.0),
                    shapes=[
                        pu.BoxShape(width=spacing - 28.0, height=20.0, friction=0.5)
                    ],
                    filter=lane.b,
                )
            )
            self.spawn_body(
                lane.name,
                position=(cx, 220.0),
                shapes=[pu.CircleShape(radius=18.0, friction=0.5)],
                mass=1.0,
                filter=lane.a,
            )
            self.add_label(lane.name, cx - 58.0, 148.0, font_size=12)
            py_hit = lane.a.can_collide_with(lane.b)
            self.add_label(
                f"exp:{'STOP' if lane.expected else 'PASS'} / "
                f"py:{'HIT' if py_hit else 'NO'}",
                cx - 58.0,
                168.0,
                font_size=11,
                color=(120, 225, 145, 255) if lane.expected else (245, 196, 78, 255),
            )

    def draw_controls(self) -> None:
        if imgui.button("Drop Again"):
            for i, lane in enumerate(_LANES):
                spacing = 820.0 / len(_LANES)
                cx = 390.0 + spacing * i + spacing * 0.5
                self.spawn_body(
                    lane.name,
                    position=(cx, 200.0),
                    shapes=[pu.CircleShape(radius=16.0, friction=0.5)],
                    mass=1.0,
                    filter=lane.a,
                    start_now=True,
                )
        imgui.separator()
        for lane in _LANES:
            hit = lane.a.can_collide_with(lane.b)
            imgui.text(f"{lane.name}: {'COLLIDE' if hit else 'PASS'}")
