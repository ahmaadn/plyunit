"""09 — Point, Exact Area & Fast AABB Queries Scene."""

from __future__ import annotations

import math

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene
from plyunit.rendering.canvas import Canvas2D


class PointAabbScene(PhysicsExampleScene):
    """Interactive point_query, exact area_query, and query_aabb_fast probe."""

    default_gravity = (0.0, 0.0)
    control_hint = "LMB: Move point_query probe"
    persisted_attrs = ("_probe_radius",)

    def build_scene(self) -> None:
        self._time = 0.0
        self._cursor = (520.0, 360.0)
        self._probe_radius = 16.0
        self.restore_controls()
        self._area_hits = 0
        self._fast_zero_hits = 0
        self._point_hits = 0

        self.spawn_static(
            pu.StaticBody(
                position=(520.0, 360.0),
                shapes=[pu.CircleShape(radius=75.0, friction=0.0)],
            )
        )
        self.spawn_static(
            pu.StaticBody(
                position=(0.0, 0.0),
                shapes=[
                    pu.SegmentShape(
                        a=(700.0, 240.0), b=(880.0, 440.0), radius=3.0, friction=0.0
                    )
                ],
            )
        )
        self.spawn_body(
            "RotatedBox",
            position=(990.0, 360.0),
            rotation=45.0,
            body_type=pu.BodyType.KINEMATIC,
            shapes=[pu.BoxShape(width=90.0, height=40.0, friction=0.0)],
        )
        self.spawn_body(
            "ZeroFilterBody",
            position=(1140.0, 360.0),
            body_type=pu.BodyType.KINEMATIC,
            shapes=[pu.BoxShape(width=60.0, height=60.0, friction=0.0)],
            filter=pu.CollisionFilter(layer=0, mask=0, group=0),
            fill=(150, 110, 240, 220),
            border=(210, 190, 255, 255),
        )

        overlay = pu.NodeUnit(name="QueryProbeOverlay")
        overlay.layer = 320
        overlay.draw = self._draw_probes
        overlay.enable_custom_draw()
        self.root.attach(overlay)

    def on_update(self, dt: float) -> None:
        self._time += dt

    def on_world_click(self, x: float, y: float, *, right: bool) -> None:
        _ = right
        self._cursor = (x, y)

    def _draw_probes(self, canvas: Canvas2D) -> None:
        px = 585.0 + math.sin(self._time * 0.9) * 24.0
        py = 425.0 + math.cos(self._time * 0.9) * 24.0
        box = pu.AABB(px, py, px + 36.0, py + 36.0)
        area_hits = self.physics.area_query(box)
        self._area_hits = len(area_hits)
        canvas.draw_rectangle(
            rect=(box.min_x, box.min_y, box.width, box.height),
            color=(255, 190, 60, 70),
            border_color=(255, 190, 60, 240),
            thickness=2.0,
        )
        canvas.draw_text(
            text=f"exact area_query hits={self._area_hits}",
            pos=(440.0, 492.0),
            font_size=12,
            color=(245, 204, 96, 255),
        )

        zero_box = pu.AABB(1102.0, 322.0, 1178.0, 398.0)
        zf_hits = self.physics.query_aabb_fast(zero_box)
        self._fast_zero_hits = len(zf_hits)
        canvas.draw_rectangle(
            rect=(zero_box.min_x, zero_box.min_y, zero_box.width, zero_box.height),
            color=(170, 110, 255, 50),
            border_color=(210, 175, 255, 240),
            thickness=2.0,
        )
        canvas.draw_text(
            text=f"layer=0,mask=0 fast_hits={self._fast_zero_hits}",
            pos=(1050.0, 412.0),
            font_size=11,
            color=(215, 185, 255, 255),
        )

        pt_hits = self.physics.point_query(
            self._cursor[0], self._cursor[1], max_distance=self._probe_radius
        )
        self._point_hits = len(pt_hits)
        canvas.draw_circle(
            center=self._cursor,
            radius=self._probe_radius,
            color=(90, 210, 255, 65),
        )
        canvas.draw_circle(
            center=self._cursor,
            radius=self._probe_radius,
            border_color=(140, 232, 255, 255),
            outline_only=True,
            thickness=1.5,
        )
        canvas.draw_text(
            text=f"point_query hits={self._point_hits}",
            pos=(self._cursor[0] - 58.0, self._cursor[1] - self._probe_radius - 18.0),
            font_size=12,
            color=(145, 230, 255, 255),
        )

    def draw_controls(self) -> None:
        _, self._probe_radius = imgui.slider_float(
            "Point max_distance", self._probe_radius, 0.0, 60.0, "%.1f px"
        )
        imgui.text(f"point_query hits: {self._point_hits}")
        imgui.text(f"corner area_query hits: {self._area_hits}")
        imgui.text(f"query_aabb_fast (0,0) hits: {self._fast_zero_hits}")
