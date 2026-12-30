"""Debug physics rendering for the current typed renderer (backend-agnostic)."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from plyunit.core.components.component import Component
from plyunit.rendering.enum import BlendMode

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from plyunit.rendering.canvas import Canvas2D
    from plyunit.rendering.render_state import RenderContext
    from plyunit.rendering.renderer import Renderer
    from plyunit.services.physics._types import AABB, PhysicsShape, StaticBody
    from plyunit.services.physics.service import (
        Physics,
        RapierAreaRecord,
        RapierBodyRecord,
    )

_COLOR_DYNAMIC = (0, 200, 50, 180)
_COLOR_DYNAMIC_SLEEPING = (80, 80, 80, 140)
_COLOR_KINEMATIC = (50, 100, 255, 180)
_COLOR_STATIC = (160, 160, 160, 140)
_COLOR_AREA = (255, 200, 0, 120)
_COLOR_CONTACT = (255, 0, 0, 255)
_COLOR_RAY_CLEAR = (0, 220, 180, 200)
_COLOR_RAY_HIT = (255, 60, 60, 220)

_DEBUG_PASS = "physics_debug"
_DEBUG_Z = 9999.0
_CULL_MARGIN = 100.0


def _transform_point(
    base_x: float,
    base_y: float,
    local_x: float,
    local_y: float,
    angle_deg: float,
) -> tuple[float, float]:
    """Transform a physics local point into world space."""
    radians = math.radians(angle_deg)
    cos_a = math.cos(radians)
    sin_a = math.sin(radians)
    return (
        base_x + local_x * cos_a - local_y * sin_a,
        base_y + local_x * sin_a + local_y * cos_a,
    )


class PhysicsDebugDraw(Component):
    """Debug draw overlay for all registered physics shapes (backend-agnostic)."""

    def __init__(
        self,
        *,
        draw_bodies: bool = True,
        draw_statics: bool = True,
        draw_areas: bool = True,
        draw_aabb: bool = False,
        draw_contacts: bool = True,
        draw_raycasts: bool = True,
        draw_paused: bool = False,
        max_debug_shapes: int | None = None,
        max_contact_points: int | None = None,
    ) -> None:
        super().__init__(name="PhysicsDebugDraw")
        self.draw_bodies = draw_bodies
        self.draw_statics = draw_statics
        self.draw_areas = draw_areas
        self.draw_aabb = draw_aabb
        self.draw_contacts = draw_contacts
        self.draw_raycasts = draw_raycasts
        self.draw_paused = draw_paused
        self.max_debug_shapes = max_debug_shapes
        self.max_contact_points = max_contact_points
        self._debug_shapes_submitted = 0
        self._physics_service: Physics | None = None

    def on_start(self) -> None:
        """Resolve the global physics service on component start."""
        if self.unit is None:
            return

        self._physics_service = self.unit.one("@Physics", scope="global")

    def render_submit(
        self, renderer: Renderer, context: RenderContext | None = None
    ) -> None:
        """Submit physics debug primitives to a world-space debug render pass."""
        if self._physics_service is None:
            return

        self._ensure_debug_pass(renderer)
        view_bb = self._view_bb()
        self._debug_shapes_submitted = 0

        if self.draw_statics:
            for static in self._physics_service.get_statics():
                if self._debug_cap_reached():
                    return
                bounds = (
                    self._physics_service.get_static_shape_bounds(static)
                    if view_bb is not None or self.draw_aabb
                    else ()
                )
                if self.draw_aabb:
                    bounds = tuple(bounds)
                if self._is_visible(bounds, view_bb):
                    self._submit_static(renderer, static, bounds)

        if self.draw_bodies:
            body_records = (
                self._physics_service.iter_body_states(include_paused=True)
                if self.draw_paused
                else self._physics_service.iter_body_states()
            )
            for record in body_records:
                if self._debug_cap_reached():
                    return
                bounds = (
                    record.shape_bounds if view_bb is not None or self.draw_aabb else ()
                )
                if self.draw_aabb:
                    bounds = tuple(bounds)
                if self._is_visible(bounds, view_bb):
                    self._submit_body_record(renderer, record, bounds)

        if self.draw_areas:
            area_records = (
                self._physics_service.iter_area_states(include_paused=True)
                if self.draw_paused
                else self._physics_service.iter_area_states()
            )
            for record in area_records:
                if self._debug_cap_reached():
                    return
                bounds = (
                    record.shape_bounds if view_bb is not None or self.draw_aabb else ()
                )
                if self.draw_aabb:
                    bounds = tuple(bounds)
                if self._is_visible(bounds, view_bb):
                    self._submit_area_record(renderer, record, bounds)

        if self.draw_contacts:
            self._submit_contact_points(renderer, view_bb)

        if self.draw_raycasts:
            self._submit_query_nodes(renderer)

    def _submit_query_nodes(self, renderer: Renderer) -> None:
        """Draw active ``RayCast2D`` and ``ShapeCast2D`` nodes in the scene tree."""
        if self.unit is None:
            return
        scene = getattr(self.unit, "_scene_tree", None)
        root = getattr(scene, "root", None) if scene is not None else None
        if root is None:
            return

        from plyunit.services.physics._types import BoxShape, CircleShape
        from plyunit.services.physics.nodes.raycast2d import RayCast2D
        from plyunit.services.physics.nodes.shapecast2d import ShapeCast2D

        stack = [root]
        while stack:
            node = stack.pop()
            if isinstance(node, RayCast2D) and node.enabled:
                start = node._last_start
                hit_pt = node.get_collision_point()
                end = (
                    hit_pt
                    if node.is_colliding() and hit_pt is not None
                    else node._last_end
                )
                color = _COLOR_RAY_HIT if node.is_colliding() else _COLOR_RAY_CLEAR
                self._submit_custom(
                    renderer,
                    lambda canvas, s=start, e=end, c=color: canvas.draw_line(
                        start=s, end=e, color=c, thickness=2.0
                    ),
                )
            elif isinstance(node, ShapeCast2D) and node.enabled:
                start = node._last_start
                hit_frac = node.get_collision_fraction(0)
                if node.is_colliding() and hit_frac is not None:
                    end = (
                        start[0] + (node._last_end[0] - start[0]) * hit_frac,
                        start[1] + (node._last_end[1] - start[1]) * hit_frac,
                    )
                else:
                    end = node._last_end
                color = _COLOR_RAY_HIT if node.is_colliding() else _COLOR_RAY_CLEAR
                self._submit_custom(
                    renderer,
                    lambda canvas, s=start, e=end, c=color: canvas.draw_line(
                        start=s, end=e, color=c, thickness=2.0
                    ),
                )
                cast_shape = node.shape
                if isinstance(cast_shape, CircleShape):
                    r = cast_shape.radius
                    self._submit_custom(
                        renderer,
                        lambda canvas, center=end, radius=r, c=color: (
                            canvas.draw_circle(
                                center=center,
                                radius=radius,
                                border_color=c,
                                outline_only=True,
                                thickness=1.5,
                            )
                        ),
                    )
                elif isinstance(cast_shape, BoxShape):
                    w, h = cast_shape.width, cast_shape.height
                    min_dim = min(w, h)
                    roundness = (
                        min(1.0, (cast_shape.radius * 2.0) / min_dim)
                        if cast_shape.radius > 0.0 and min_dim > 0.0
                        else 0.0
                    )
                    rect = (end[0], end[1], w, h)
                    origin = (w * 0.5, h * 0.5)

                    def _draw_box_cast(
                        canvas: Canvas2D,
                        r: tuple[float, float, float, float] = rect,
                        o: tuple[float, float] = origin,
                        rd: float = roundness,
                        c: tuple[int, int, int, int] = color,
                    ) -> None:
                        canvas.draw_rectangle(
                            rect=r,
                            border_color=c,
                            outline_only=True,
                            thickness=1.5,
                            roundness=rd,
                            origin=o,
                        )

                    self._submit_custom(renderer, _draw_box_cast)
            children = getattr(node, "children", None)
            if children:
                stack.extend(children)

    def _debug_cap_reached(self) -> bool:
        if self.max_debug_shapes is None:
            return False
        return self._debug_shapes_submitted >= self.max_debug_shapes

    def _consume_debug_shapes(self, count: int) -> bool:
        if self.max_debug_shapes is None:
            return True
        if self._debug_shapes_submitted >= self.max_debug_shapes:
            return False
        self._debug_shapes_submitted += count
        return True

    def draw(self, canvas: Canvas2D) -> None:
        _ = canvas

    def _active_scene_camera(self, renderer: Renderer | None = None):
        scene = self.unit._scene_tree if self.unit is not None else None
        if scene is not None and scene.active_camera is not None:
            return scene.active_camera
        if renderer is not None:
            world_pass = renderer.get_pass("world")
            if world_pass is not None and world_pass.camera is not None:
                return world_pass.camera
        return None

    def _ensure_debug_pass(self, renderer: Renderer) -> None:
        camera = self._active_scene_camera(renderer)
        renderer.create_pass(
            _DEBUG_PASS,
            order=5,
            min_layer=None,
            max_layer=None,
            screen_space=False,
            camera=camera,
            viewport_scissor=getattr(camera, "viewport", None)
            if camera is not None
            else None,
        )

    def _view_bb(self) -> tuple[float, float, float, float] | None:
        camera = self._active_scene_camera()
        if camera is None or not hasattr(camera, "get_view_rect"):
            return None

        left, top, right, bottom = camera.get_view_rect()
        min_x = min(left, right) - _CULL_MARGIN
        max_x = max(left, right) + _CULL_MARGIN
        min_y = min(top, bottom) - _CULL_MARGIN
        max_y = max(top, bottom) + _CULL_MARGIN
        return (min_x, min_y, max_x, max_y)

    @staticmethod
    def _is_visible(
        bounds: Iterable[AABB], view_bb: tuple[float, float, float, float] | None
    ) -> bool:
        if view_bb is None:
            return True

        view_left, view_top, view_right, view_bottom = view_bb
        for b in bounds:
            if (
                b.max_x >= view_left
                and b.min_x <= view_right
                and b.max_y >= view_top
                and b.min_y <= view_bottom
            ):
                return True
        return False

    def _submit_body_record(
        self, renderer: Renderer, record: RapierBodyRecord, bounds: Iterable[AABB]
    ) -> None:
        from plyunit.services.physics._types import BodyType

        if record.is_sleeping:
            color = _COLOR_DYNAMIC_SLEEPING
        elif record.body_type == BodyType.KINEMATIC:
            color = _COLOR_KINEMATIC
        else:
            color = _COLOR_DYNAMIC

        pos_x, pos_y, angle = self._record_transform(record)
        self._submit_shapes(
            renderer,
            record.shape_defs,
            pos_x,
            pos_y,
            angle,
            color,
            sensor_fill=False,
        )
        if self.draw_aabb:
            self._submit_aabb(renderer, bounds, color)

    def _submit_static(
        self, renderer: Renderer, static: StaticBody, bounds: Iterable[AABB]
    ) -> None:
        pos_x, pos_y = static.position
        self._submit_shapes(
            renderer,
            static.shapes,
            pos_x,
            pos_y,
            0.0,
            _COLOR_STATIC,
            sensor_fill=False,
        )
        if self.draw_aabb:
            self._submit_aabb(renderer, bounds, _COLOR_STATIC)

    def _submit_area_record(
        self, renderer: Renderer, record: RapierAreaRecord, bounds: Iterable[AABB]
    ) -> None:
        pos_x, pos_y, angle = self._record_transform(record)
        self._submit_shapes(
            renderer,
            record.shape_defs,
            pos_x,
            pos_y,
            angle,
            _COLOR_AREA,
            sensor_fill=True,
        )
        if self.draw_aabb:
            self._submit_aabb(renderer, bounds, _COLOR_AREA)

    def _submit_shapes(
        self,
        renderer: Renderer,
        shapes: list[PhysicsShape],
        pos_x: float,
        pos_y: float,
        angle_deg: float,
        color: tuple[int, int, int, int],
        *,
        sensor_fill: bool,
    ) -> None:
        from plyunit.services.physics._types import (
            BoxShape,
            CircleShape,
            PolygonShape,
            SegmentShape,
        )

        for shape in shapes:
            if not self._consume_debug_shapes(1):
                return
            ox, oy = shape.offset
            shape_x, shape_y = _transform_point(pos_x, pos_y, ox, oy, angle_deg)

            if isinstance(shape, CircleShape):
                center = (shape_x, shape_y)
                radius = shape.radius
                fill = (color[0], color[1], color[2], 40) if sensor_fill else None
                self._submit_custom(
                    renderer,
                    lambda canvas, center=center, radius=radius, fill=fill: (
                        canvas.draw_circle(
                            center=center,
                            radius=radius,
                            color=fill,
                            border_color=color,
                            outline_only=not sensor_fill,
                            thickness=2.0,
                        )
                    ),
                )
                end_x = shape_x + math.cos(math.radians(angle_deg)) * shape.radius
                end_y = shape_y + math.sin(math.radians(angle_deg)) * shape.radius
                end = (end_x, end_y)
                self._submit_custom(
                    renderer,
                    lambda canvas, start=center, end=end: canvas.draw_line(
                        start=start,
                        end=end,
                        color=color,
                        thickness=1.5,
                    ),
                )
                continue

            if isinstance(shape, BoxShape):
                rect = (shape_x, shape_y, shape.width, shape.height)
                origin = (shape.width / 2.0, shape.height / 2.0)
                min_dim = min(shape.width, shape.height)
                roundness = (
                    min(1.0, (shape.radius * 2.0) / min_dim)
                    if shape.radius > 0.0 and min_dim > 0.0
                    else 0.0
                )
                self._submit_custom(
                    renderer,
                    lambda canvas, rect=rect, origin=origin, rd=roundness: (
                        canvas.draw_rectangle(
                            rect=rect,
                            color=(color[0], color[1], color[2], 40)
                            if sensor_fill
                            else None,
                            border_color=color,
                            outline_only=not sensor_fill,
                            thickness=2.0,
                            roundness=rd,
                            rotation=angle_deg,
                            origin=origin,
                        )
                    ),
                )
                continue

            if isinstance(shape, SegmentShape):
                start = _transform_point(
                    pos_x,
                    pos_y,
                    ox + shape.a[0],
                    oy + shape.a[1],
                    angle_deg,
                )
                end = _transform_point(
                    pos_x,
                    pos_y,
                    ox + shape.b[0],
                    oy + shape.b[1],
                    angle_deg,
                )
                thickness = max(2.0, shape.radius * 2.0)
                self._submit_custom(
                    renderer,
                    lambda canvas, start=start, end=end, thickness=thickness: (
                        canvas.draw_line(
                            start=start,
                            end=end,
                            color=color,
                            thickness=thickness,
                        )
                    ),
                )
                continue

            if isinstance(shape, PolygonShape) and len(shape.vertices) >= 3:
                vertices = shape.vertices
                for index, start_local in enumerate(vertices):
                    end_local = vertices[(index + 1) % len(vertices)]
                    start = _transform_point(
                        pos_x,
                        pos_y,
                        ox + start_local[0],
                        oy + start_local[1],
                        angle_deg,
                    )
                    end = _transform_point(
                        pos_x,
                        pos_y,
                        ox + end_local[0],
                        oy + end_local[1],
                        angle_deg,
                    )
                    self._submit_custom(
                        renderer,
                        lambda canvas, start=start, end=end: canvas.draw_line(
                            start=start,
                            end=end,
                            color=color,
                            thickness=2.0,
                        ),
                    )

    def _submit_aabb(
        self,
        renderer: Renderer,
        bounds: Iterable[AABB],
        color: tuple[int, int, int, int],
    ) -> None:
        for b in bounds:
            rect = (b.min_x, b.min_y, b.max_x - b.min_x, b.max_y - b.min_y)
            self._submit_custom(
                renderer,
                lambda canvas, rect=rect: canvas.draw_rectangle(
                    rect=rect,
                    border_color=color,
                    outline_only=True,
                    thickness=1.0,
                ),
            )

    def _submit_contact_points(
        self,
        renderer: Renderer,
        view_bb: tuple[float, float, float, float] | None = None,
    ) -> None:
        if self._physics_service is None:
            return

        submitted = 0
        for px, py in self._physics_service.iter_contact_points():
            if (
                self.max_contact_points is not None
                and submitted >= self.max_contact_points
            ):
                return
            if view_bb is not None:
                left, top, right, bottom = view_bb
                if px < left or px > right or py < top or py > bottom:
                    continue
            self._submit_custom(
                renderer,
                lambda canvas, center=(px, py): canvas.draw_circle(
                    center=center,
                    radius=3.0,
                    color=_COLOR_CONTACT,
                ),
            )
            submitted += 1

    def _record_transform(
        self, record: RapierBodyRecord | RapierAreaRecord
    ) -> tuple[float, float, float]:
        return record.interpolated(self._render_alpha())

    def _render_alpha(self) -> float:
        if self.unit is None:
            return 1.0

        window = self.unit.one_or_none("@Window", scope="global")
        if window is None:
            return 1.0
        return float(window.alpha)

    @staticmethod
    def _submit_custom(
        renderer: Renderer,
        draw_func: Callable[[Canvas2D], None],
    ) -> None:
        renderer.render_custom(
            draw_func=draw_func,
            z=_DEBUG_Z,
            layer=0,
            pass_name=_DEBUG_PASS,
            blend_mode=BlendMode.ALPHA,
            screen_space=False,
        )
