"""11 — Shape Cast vs Real Collider Bounds Scene."""

from __future__ import annotations

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene
from plyunit.rendering.canvas import Canvas2D


class ShapeCastScene(PhysicsExampleScene):
    """Compare shape_cast sweep hits with real collider AABB bounds."""

    default_gravity = (0.0, 0.0)
    control_hint = "Adjust cast shape and corner radius in Inspector"
    persisted_attrs = ("_shape_kind", "_size", "_corner_radius", "_offset_y")

    def build_scene(self) -> None:
        self._shape_kind = 0  # 0 = rounded box, 1 = circle
        self._size = 36.0
        self._corner_radius = 10.0
        self._offset_y = 0.0
        self.restore_controls()
        self._probe_node: pu.NodeUnit | None = None
        self._probe_body: pu.PhysicsBody | None = None

        self.spawn_static(
            pu.StaticBody(
                position=(920.0, 380.0),
                shapes=[pu.BoxShape(width=64.0, height=220.0, friction=0.0)],
            )
        )
        self._probe_node, self._probe_body = self.spawn_body(
            "ProbeCollider",
            position=(500.0, 380.0),
            body_type=pu.BodyType.KINEMATIC,
            shapes=[self._build_shape()],
        )

        overlay = pu.NodeUnit(name="ShapeCastOverlay")
        overlay.layer = 320
        overlay.draw = self._draw_cast
        overlay.enable_custom_draw()
        self.root.attach(overlay)

    def _build_shape(self) -> pu.BoxShape | pu.CircleShape:
        if self._shape_kind == 1:
            return pu.CircleShape(radius=self._size * 0.5, friction=0.0)
        max_r = max(0.0, self._size * 0.5 - 0.1)
        r = min(self._corner_radius, max_r)
        return pu.BoxShape(width=self._size, height=self._size, radius=r, friction=0.0)

    def _sync_probe_shape(self) -> None:
        if self._probe_body is None:
            return
        self._probe_body.shapes = [self._build_shape()]
        if self._probe_body._registered:
            self.physics.sync_body_shapes(self._probe_body)

    def _draw_cast(self, canvas: Canvas2D) -> None:
        if self._probe_body is None:
            return
        start = (500.0, 380.0 + self._offset_y)
        end = (1040.0, 380.0 + self._offset_y)
        shape = self._build_shape()
        hits = self.physics.shape_cast(shape, start, end)
        canvas.draw_line(
            start=start, end=end, color=(120, 175, 245, 110), thickness=1.5
        )

        if self._probe_body._physics_handle is not None:
            rec = next(
                (
                    r
                    for r in self.physics.iter_body_states()
                    if r.handle == self._probe_body._physics_handle
                ),
                None,
            )
            if rec is not None:
                for b in rec.shape_bounds:
                    canvas.draw_rectangle(
                        rect=(b.min_x, b.min_y, b.width, b.height),
                        color=(80, 210, 120, 45),
                        border_color=(80, 240, 140, 235),
                        thickness=2.0,
                    )

        if hits:
            hit = hits[0]
            hx = start[0] + (end[0] - start[0]) * hit.fraction
            hy = start[1] + (end[1] - start[1]) * hit.fraction
            if isinstance(shape, pu.CircleShape):
                canvas.draw_circle(
                    center=(hx, hy),
                    radius=shape.radius,
                    color=(244, 96, 86, 75),
                )
                canvas.draw_circle(
                    center=(hx, hy),
                    radius=shape.radius,
                    border_color=(244, 110, 100, 255),
                    outline_only=True,
                    thickness=2.0,
                )
            else:
                rd = min(1.0, (shape.radius * 2.0) / shape.width)
                canvas.draw_rectangle(
                    rect=(hx, hy, shape.width, shape.height),
                    color=(244, 96, 86, 75),
                    border_color=(244, 110, 100, 255),
                    thickness=2.0,
                    roundness=rd,
                    origin=(shape.width * 0.5, shape.height * 0.5),
                )
            canvas.draw_text(
                text=f"fraction={hit.fraction:.3f} hit_x={hx:.1f}",
                pos=(hx - 70.0, hy - self._size * 0.5 - 24.0),
                font_size=12,
                color=(255, 165, 145, 255),
            )

    def draw_controls(self) -> None:
        c0, self._shape_kind = imgui.radio_button("Box / Rounded", self._shape_kind, 0)
        imgui.same_line()
        c1, self._shape_kind = imgui.radio_button("Circle", self._shape_kind, 1)
        cs, self._size = imgui.slider_float("Size", self._size, 12.0, 72.0, "%.0f px")
        cr = False
        if self._shape_kind == 0:
            cr, self._corner_radius = imgui.slider_float(
                "Corner Radius", self._corner_radius, 0.0, self._size * 0.49, "%.1f px"
            )
        _, self._offset_y = imgui.slider_float(
            "Sweep Offset Y", self._offset_y, -140.0, 140.0, "%.0f px"
        )
        if c0 or c1 or cs or cr:
            self._sync_probe_shape()
