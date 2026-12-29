"""Shared SceneUnit, NodeUnit, Component, and ImGui base for physics examples."""

from __future__ import annotations

import math
import time
from typing import TYPE_CHECKING, Any

import raylib as rl
from imgui_bundle import imgui

import plyunit as pu
from examples.physics._registry import EXAMPLES, ExampleMeta
from plyunit.rendering.canvas import Canvas2D

if TYPE_CHECKING:
    from examples.physics._app import PhysicsSuiteApp

WORLD_WIDTH = 1280.0
WORLD_HEIGHT = 720.0
SIDEBAR_WIDTH = 272.0
BG_COLOR: tuple[int, int, int, int] = (18, 22, 32, 255)

_COLOR_DYNAMIC = (80, 205, 115, 220)
_COLOR_DYNAMIC_BORDER = (175, 245, 195, 255)
_COLOR_SLEEPING = (82, 86, 102, 185)
_COLOR_SLEEPING_BORDER = (132, 138, 158, 220)
_COLOR_KINEMATIC = (74, 145, 250, 220)
_COLOR_KINEMATIC_BORDER = (165, 208, 255, 255)
_COLOR_STATIC = (86, 98, 120, 230)
_COLOR_STATIC_BORDER = (150, 165, 190, 255)
_COLOR_ONE_WAY = (66, 178, 130, 220)
_COLOR_ONE_WAY_BORDER = (140, 242, 192, 255)
_COLOR_AREA = (250, 200, 60, 70)
_COLOR_AREA_BORDER = (255, 220, 80, 230)
_COLOR_SENSOR = (255, 185, 65, 78)
_COLOR_SENSOR_BORDER = (255, 212, 92, 230)


def draw_physics_shape(
    canvas: Canvas2D,
    shape: pu.PhysicsShape,
    bx: float,
    by: float,
    brot_deg: float,
    *,
    fill: tuple[int, int, int, int],
    border: tuple[int, int, int, int],
    thickness: float = 1.5,
) -> None:
    """Render one plyunit physics shape in world space via ``Canvas2D``."""
    rad = math.radians(brot_deg)
    cos_r = math.cos(rad)
    sin_r = math.sin(rad)
    ox, oy = shape.offset
    wx = bx + ox * cos_r - oy * sin_r
    wy = by + ox * sin_r + oy * cos_r
    if not (math.isfinite(wx) and math.isfinite(wy)):
        return

    if isinstance(shape, pu.CircleShape):
        r = max(1.0, float(shape.radius))
        if not math.isfinite(r):
            return
        center = (wx, wy)
        canvas.draw_circle(center=center, radius=r, color=fill)
        canvas.draw_circle(
            center=center,
            radius=r,
            border_color=border,
            outline_only=True,
            thickness=thickness,
        )
        canvas.draw_line(
            start=center,
            end=(wx + cos_r * r * 0.85, wy + sin_r * r * 0.85),
            color=border,
            thickness=thickness,
        )
    elif isinstance(shape, pu.BoxShape):
        w = max(1.0, float(shape.width))
        h = max(1.0, float(shape.height))
        if not (math.isfinite(w) and math.isfinite(h)):
            return
        min_dim = min(w, h)
        roundness = (
            min(1.0, (float(shape.radius) * 2.0) / min_dim)
            if shape.radius > 0.0 and min_dim > 0.0
            else 0.0
        )
        canvas.draw_rectangle(
            rect=(wx, wy, w, h),
            color=fill,
            border_color=border,
            thickness=thickness,
            roundness=roundness,
            rotation=brot_deg,
            origin=(w * 0.5, h * 0.5),
        )
    elif isinstance(shape, pu.SegmentShape):
        ax, ay = shape.a
        bx2, by2 = shape.b
        p1 = (wx + ax * cos_r - ay * sin_r, wy + ax * sin_r + ay * cos_r)
        p2 = (wx + bx2 * cos_r - by2 * sin_r, wy + bx2 * sin_r + by2 * cos_r)
        if not all(math.isfinite(v) for v in (*p1, *p2)):
            return
        canvas.draw_line(
            start=p1,
            end=p2,
            color=border,
            thickness=max(2.0, float(shape.radius) * 2.0),
        )
    elif isinstance(shape, pu.PolygonShape) and len(shape.vertices) >= 3:
        pts: list[tuple[float, float]] = []
        for vx, vy in shape.vertices:
            px = wx + vx * cos_r - vy * sin_r
            py = wy + vx * sin_r + vy * cos_r
            if not (math.isfinite(px) and math.isfinite(py)):
                return
            pts.append((px, py))
        for i in range(len(pts)):
            canvas.draw_line(
                start=pts[i],
                end=pts[(i + 1) % len(pts)],
                color=border,
                thickness=max(1.5, thickness),
            )


class PhysicsShapeVisual(pu.Component):
    """Render all shapes of the owning ``NodeUnit``'s physics component."""

    def __init__(
        self,
        source: pu.PhysicsBody | pu.PhysicsArea,
        *,
        fill: tuple[int, int, int, int] | None = None,
        border: tuple[int, int, int, int] | None = None,
        show_sleep: bool = True,
        thickness: float = 1.5,
    ) -> None:
        super().__init__(name="PhysicsShapeVisual")
        self._source = source
        self._fill = fill
        self._border = border
        self._show_sleep = show_sleep
        self._thickness = thickness

    def on_attach(self) -> None:
        if self.unit is not None:
            self.unit.draw = self.draw
            self.unit.enable_custom_draw()

    def _palette(self) -> tuple[tuple[int, int, int, int], tuple[int, int, int, int]]:
        if isinstance(self._source, pu.PhysicsArea):
            return (
                self._fill or _COLOR_AREA,
                self._border or _COLOR_AREA_BORDER,
            )
        if self._source.is_one_way:
            return (
                self._fill or _COLOR_ONE_WAY,
                self._border or _COLOR_ONE_WAY_BORDER,
            )
        if self._source.body_type == pu.BodyType.KINEMATIC:
            return (
                self._fill or _COLOR_KINEMATIC,
                self._border or _COLOR_KINEMATIC_BORDER,
            )
        if self._show_sleep and self._source.is_sleeping:
            return (_COLOR_SLEEPING, _COLOR_SLEEPING_BORDER)
        return (
            self._fill or _COLOR_DYNAMIC,
            self._border or _COLOR_DYNAMIC_BORDER,
        )

    def draw(self, canvas: Canvas2D) -> None:
        if self.unit is None:
            return
        world = self.unit.world_transform_lerp()
        px, py = world.position
        rot = world.rotation
        base_fill, base_border = self._palette()
        for shape in self._source.shapes:
            if shape.is_sensor and not isinstance(self._source, pu.PhysicsArea):
                fill, border = _COLOR_SENSOR, _COLOR_SENSOR_BORDER
            else:
                fill, border = base_fill, base_border
            draw_physics_shape(
                canvas,
                shape,
                px,
                py,
                rot,
                fill=fill,
                border=border,
                thickness=self._thickness,
            )


class StaticBodyVisual(pu.Component):
    """Render a static ``StaticBody`` attached to a ``NodeUnit``."""

    def __init__(
        self,
        static: pu.StaticBody,
        *,
        fill: tuple[int, int, int, int] | None = None,
        border: tuple[int, int, int, int] | None = None,
        thickness: float = 1.5,
    ) -> None:
        super().__init__(name="StaticBodyVisual")
        self._static = static
        is_one_way = static.is_one_way or (
            isinstance(static.user_data, dict)
            and bool(static.user_data.get("is_one_way"))
        )
        self._fill = fill or (_COLOR_ONE_WAY if is_one_way else _COLOR_STATIC)
        self._border = border or (
            _COLOR_ONE_WAY_BORDER if is_one_way else _COLOR_STATIC_BORDER
        )
        self._thickness = thickness

    def on_attach(self) -> None:
        if self.unit is not None:
            self.unit.draw = self.draw
            self.unit.enable_custom_draw()

    def draw(self, canvas: Canvas2D) -> None:
        sx, sy = self._static.position
        for shape in self._static.shapes:
            draw_physics_shape(
                canvas,
                shape,
                sx,
                sy,
                0.0,
                fill=self._fill,
                border=self._border,
                thickness=self._thickness,
            )


class JointLinesNode(pu.NodeUnit):
    """Render live lines connecting pairs of ``NodeUnit``s joined by constraints."""

    def __init__(self) -> None:
        super().__init__(name="JointLines")
        self.layer = 140
        self._links: list[
            tuple[pu.NodeUnit, pu.NodeUnit, tuple[int, int, int, int], float]
        ] = []
        self.draw = self._draw_links
        self.enable_custom_draw()

    def add_link(
        self,
        node_a: pu.NodeUnit,
        node_b: pu.NodeUnit,
        *,
        color: tuple[int, int, int, int] = (242, 206, 112, 230),
        thickness: float = 2.0,
    ) -> None:
        self._links.append((node_a, node_b, color, thickness))

    def clear(self) -> None:
        self._links.clear()

    def _draw_links(self, canvas: Canvas2D) -> None:
        for node_a, node_b, color, thickness in self._links:
            pa = node_a.world_transform_lerp().position
            pb = node_b.world_transform_lerp().position
            if all(math.isfinite(v) for v in (*pa, *pb)):
                canvas.draw_line(start=pa, end=pb, color=color, thickness=thickness)


class PhysicsExampleScene(pu.SceneUnit):
    """Base ``SceneUnit`` shared by all interactive physics examples.

    Provides:
      - Automatic ``@Physics`` reset on load/unload
      - ``PhysicsDebugDraw`` node with ImGui toggle flags
      - ``JointLinesNode`` for rendering joint connections
      - Unified ImGui inspector panel (navigation, solver controls, live metrics)
      - Proper mouse/keyboard capture guards against ImGui
    """

    default_gravity: tuple[float, float] = (0.0, 900.0)
    default_iterations: int = 4
    default_damping: float = 1.0
    default_sleep_enabled: bool = True
    default_sleep_threshold: float = 0.5
    default_debug_draw: bool = False
    control_hint: str = ""
    persisted_attrs: tuple[str, ...] = ()

    def __init__(
        self,
        app_host: PhysicsSuiteApp,
        meta: ExampleMeta,
        *,
        initial_state: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(f"Physics:{meta.slug}", pass_name="world")
        self.app_host = app_host
        self.meta = meta
        self._initial_state: dict[str, Any] = initial_state or {}
        self._saved_controls: dict[str, Any] = dict(
            self._initial_state.get("controls", {})
        )
        self.physics: pu.Physics = None  # type: ignore[assignment]
        self.imgui: pu.ImGui = None  # type: ignore[assignment]
        self.debug_draw: pu.PhysicsDebugDraw | None = None
        self.joint_lines: JointLinesNode | None = None

        self._physics_ready = False
        self._pending_velocities: list[
            tuple[pu.PhysicsBody, tuple[float, float], float | None]
        ] = []
        self._pending_joint_calls: list[Any] = []
        self._created_joints: list[pu.JointHandle] = []
        self._last_fps = 0.0
        self._last_frame = time.perf_counter()
        self._grav_x = self.default_gravity[0]
        self._grav_y = self.default_gravity[1]
        self._iterations = self.default_iterations
        self._damping = self.default_damping
        self._show_inspector = True
        self._overlay_labels: list[
            tuple[str, float, float, tuple[int, int, int, int], int]
        ] = []

    def on_load(self) -> None:
        self.physics = self.one("@Physics", scope="global")
        self.imgui = self.one("@ImGui", scope="global")

        solver_state: dict[str, Any] = self._initial_state.get("solver", {})
        debug_state: dict[str, Any] = self._initial_state.get("debug", {})
        ui_state: dict[str, Any] = self._initial_state.get("ui", {})

        self._grav_x = float(solver_state.get("grav_x", self.default_gravity[0]))
        self._grav_y = float(solver_state.get("grav_y", self.default_gravity[1]))
        self._iterations = int(solver_state.get("iterations", self.default_iterations))
        self._damping = float(solver_state.get("damping", self.default_damping))
        self._show_inspector = bool(ui_state.get("show_inspector", True))

        self.physics.clear_statics()
        self.physics.profile_enabled = True
        self.physics.set_gravity(self._grav_x, self._grav_y)
        self.physics.set_iterations(self._iterations)
        self.physics.set_damping(self._damping)
        self.physics.set_sleeping(
            self.default_sleep_enabled, self.default_sleep_threshold
        )

        self._physics_ready = False
        self._pending_velocities.clear()
        self._pending_joint_calls.clear()
        self._created_joints.clear()
        self._overlay_labels.clear()

        self.app_host.set_paused(False)

        debug_node = pu.NodeUnit(name="PhysicsDebugDrawNode")
        debug_node.layer = 500
        self.debug_draw = pu.PhysicsDebugDraw(
            draw_bodies=bool(debug_state.get("draw_bodies", True)),
            draw_statics=bool(debug_state.get("draw_statics", True)),
            draw_areas=bool(debug_state.get("draw_areas", True)),
            draw_aabb=bool(debug_state.get("draw_aabb", False)),
            draw_contacts=bool(debug_state.get("draw_contacts", True)),
            draw_raycasts=bool(debug_state.get("draw_raycasts", True)),
        )
        self.debug_draw.enabled = bool(
            debug_state.get("enabled", self.default_debug_draw)
        )
        debug_node.add_component(self.debug_draw)
        self.root.attach(debug_node)

        self.joint_lines = JointLinesNode()
        self.root.attach(self.joint_lines)

        labels_node = pu.NodeUnit(name="WorldLabels")
        labels_node.layer = 400
        labels_node.draw = self._draw_world_labels
        labels_node.enable_custom_draw()
        self.root.attach(labels_node)

        self.build_scene()
        self.imgui.add_draw(self._draw_inspector)

    def on_unload(self) -> None:
        self.imgui.remove_draw(self._draw_inspector)
        for jid in self._created_joints:
            self.physics.remove_joint(jid)
        self._created_joints.clear()
        self.physics.clear_statics()
        self.app_host.set_paused(False)

    # ------------------------------------------------------------------
    # Subclass hooks
    # ------------------------------------------------------------------

    def restore_controls(self) -> None:
        """Apply saved scene control values after defaults are initialized."""
        for attr in self.persisted_attrs:
            if attr in self._saved_controls:
                setattr(self, attr, self._saved_controls[attr])

    def capture_controls(self) -> dict[str, Any]:
        """Snapshot scene control values preserved across Reset."""
        return {
            attr: getattr(self, attr)
            for attr in self.persisted_attrs
            if hasattr(self, attr)
        }

    def capture_state(self) -> dict[str, Any]:
        """Snapshot Solver, Debug Draw, Inspector visibility, and Scene Controls."""
        debug_state: dict[str, bool] = {}
        if self.debug_draw is not None:
            debug_state = {
                "enabled": self.debug_draw.enabled,
                "draw_bodies": self.debug_draw.draw_bodies,
                "draw_statics": self.debug_draw.draw_statics,
                "draw_areas": self.debug_draw.draw_areas,
                "draw_aabb": self.debug_draw.draw_aabb,
                "draw_contacts": self.debug_draw.draw_contacts,
                "draw_raycasts": self.debug_draw.draw_raycasts,
            }
        return {
            "solver": {
                "grav_x": self._grav_x,
                "grav_y": self._grav_y,
                "iterations": self._iterations,
                "damping": self._damping,
            },
            "debug": debug_state,
            "ui": {"show_inspector": self._show_inspector},
            "controls": self.capture_controls(),
        }

    def build_scene(self) -> None:
        """Populate ``self.root`` with ``NodeUnit``s and ``StaticBody`` geometry."""

    def on_physics_ready(self) -> None:
        """Run once after initial bodies and areas have registered with ``@Physics``."""

    def on_update(self, dt: float) -> None:
        """Per-fixed-step scene update after initial physics registration."""
        _ = dt

    def on_world_click(self, x: float, y: float, *, right: bool) -> None:
        """Called when the user clicks the world outside ImGui windows."""
        _ = (x, y, right)

    def draw_controls(self) -> None:
        """Render scene-specific ImGui widgets inside the inspector panel."""

    def draw_extra_overlay(self) -> None:
        """Optionally draw additional ImGui windows for this scene."""

    # ------------------------------------------------------------------
    # Helper builders using the plyunit ecosystem
    # ------------------------------------------------------------------

    def add_label(
        self,
        text: str,
        x: float,
        y: float,
        *,
        color: tuple[int, int, int, int] = (218, 228, 246, 235),
        font_size: int = 13,
    ) -> None:
        self._overlay_labels.append((text, x, y, color, font_size))

    def _draw_world_labels(self, canvas: Canvas2D) -> None:
        for text, x, y, color, font_size in self._overlay_labels:
            canvas.draw_text(
                text=text,
                pos=(x, y),
                font_size=font_size,
                color=color,
            )

    def add_box_arena(
        self,
        *,
        width: float = WORLD_WIDTH,
        height: float = WORLD_HEIGHT,
        margin: float = 36.0,
        left_margin: float = SIDEBAR_WIDTH + 16.0,
        wall_thickness: float = 36.0,
        friction: float = 0.6,
        elasticity: float = 0.0,
        top_wall: bool = False,
    ) -> list[pu.StaticBody]:
        floor_y = height - margin
        wall_h = height - margin * 2.0
        inner_w = width - left_margin - margin
        center_x = left_margin + inner_w * 0.5
        floor_w = inner_w + wall_thickness
        specs: list[tuple[tuple[float, float], float, float]] = [
            ((center_x, floor_y + wall_thickness * 0.5), floor_w, wall_thickness),
            (
                (left_margin - wall_thickness * 0.5, height * 0.5),
                wall_thickness,
                wall_h + wall_thickness,
            ),
            (
                (width - margin + wall_thickness * 0.5, height * 0.5),
                wall_thickness,
                wall_h + wall_thickness,
            ),
        ]
        if top_wall:
            specs.append((
                (center_x, margin - wall_thickness * 0.5),
                floor_w,
                wall_thickness,
            ))
        created: list[pu.StaticBody] = []
        for pos, w, h in specs:
            sb = pu.StaticBody(
                position=pos,
                shapes=[
                    pu.BoxShape(
                        width=w, height=h, friction=friction, elasticity=elasticity
                    )
                ],
            )
            self.spawn_static(sb)
            created.append(sb)
        return created

    def spawn_static(
        self,
        static: pu.StaticBody,
        *,
        name: str = "StaticBody",
        fill: tuple[int, int, int, int] | None = None,
        border: tuple[int, int, int, int] | None = None,
        layer: int = 80,
    ) -> pu.NodeUnit:
        self.physics.add_static(static)
        node = pu.NodeUnit(name=name)
        node.layer = layer
        node.transform.set_position(*static.position)
        node.add_component(StaticBodyVisual(static, fill=fill, border=border))
        self.root.attach(node)
        return node

    def spawn_body(
        self,
        name: str,
        *,
        position: tuple[float, float],
        shapes: list[pu.PhysicsShape],
        body_type: pu.BodyType = pu.BodyType.DYNAMIC,
        mass: float = 1.0,
        rotation: float = 0.0,
        filter: pu.CollisionFilter | None = None,
        fixed_rotation: bool = False,
        gravity_scale: float = 1.0,
        linear_damping: float = 0.0,
        angular_damping: float = 0.0,
        is_one_way: bool = False,
        velocity: tuple[float, float] | None = None,
        angular_velocity: float | None = None,
        fill: tuple[int, int, int, int] | None = None,
        border: tuple[int, int, int, int] | None = None,
        show_sleep: bool = True,
        layer: int = 120,
        start_now: bool = False,
        parent: pu.NodeUnit | None = None,
    ) -> tuple[pu.NodeUnit, pu.PhysicsBody]:
        node = pu.NodeUnit(name=name)
        node.layer = layer
        node.transform.set_position(*position)
        node.transform.set_rotation(rotation)
        body = pu.PhysicsBody(
            body_type=body_type,
            mass=mass,
            name=name,
            is_one_way=is_one_way,
        )
        body.fixed_rotation = fixed_rotation
        body.gravity_scale = gravity_scale
        body.linear_damping = linear_damping
        body.angular_damping = angular_damping
        if filter is not None:
            body.filter = filter
        for shape in shapes:
            body.add_shape(shape)
        node.add_component(body)
        node.add_component(
            PhysicsShapeVisual(body, fill=fill, border=border, show_sleep=show_sleep)
        )
        target_parent = parent if parent is not None else self.root
        target_parent.attach(node)

        if start_now:
            self.sync_hierarchy_and_world_transforms()
            self.start_component(body)
            if velocity is not None:
                body.velocity = velocity
            if angular_velocity is not None:
                body.angular_velocity = angular_velocity
        elif velocity is not None or angular_velocity is not None:
            self._pending_velocities.append((
                body,
                velocity or (0.0, 0.0),
                angular_velocity,
            ))
        return node, body

    def spawn_area(
        self,
        name: str,
        *,
        position: tuple[float, float],
        shapes: list[pu.PhysicsShape],
        rotation: float = 0.0,
        filter: pu.CollisionFilter | None = None,
        monitoring: bool = True,
        monitorable: bool = True,
        fill: tuple[int, int, int, int] | None = None,
        border: tuple[int, int, int, int] | None = None,
        layer: int = 110,
    ) -> tuple[pu.NodeUnit, pu.PhysicsArea]:
        node = pu.NodeUnit(name=name)
        node.layer = layer
        node.transform.set_position(*position)
        node.transform.set_rotation(rotation)
        area = pu.PhysicsArea(name=name)
        area.monitoring = monitoring
        area.monitorable = monitorable
        if filter is not None:
            area.filter = filter
        for shape in shapes:
            area.add_shape(shape)
        node.add_component(area)
        node.add_component(PhysicsShapeVisual(area, fill=fill, border=border))
        self.root.attach(node)
        return node, area

    def add_pin_joint(
        self,
        node_a: pu.NodeUnit,
        body_a: pu.PhysicsBody,
        node_b: pu.NodeUnit,
        body_b: pu.PhysicsBody,
        *,
        anchor_a: tuple[float, float] = (0.0, 0.0),
        anchor_b: tuple[float, float] = (0.0, 0.0),
        line_color: tuple[int, int, int, int] = (242, 206, 112, 230),
    ) -> pu.JointHandle | None:
        if self._physics_ready:
            jid = self.physics.add_pin_joint(
                body_a, body_b, anchor_a=anchor_a, anchor_b=anchor_b
            )
            self._created_joints.append(jid)
            if self.joint_lines is not None:
                self.joint_lines.add_link(node_a, node_b, color=line_color)
            return jid

        def _create() -> None:
            jid = self.physics.add_pin_joint(
                body_a, body_b, anchor_a=anchor_a, anchor_b=anchor_b
            )
            self._created_joints.append(jid)
            if self.joint_lines is not None:
                self.joint_lines.add_link(node_a, node_b, color=line_color)

        self._pending_joint_calls.append(_create)
        return None

    def add_distance_joint(
        self,
        node_a: pu.NodeUnit,
        body_a: pu.PhysicsBody,
        node_b: pu.NodeUnit,
        body_b: pu.PhysicsBody,
        *,
        anchor_a: tuple[float, float] = (0.0, 0.0),
        anchor_b: tuple[float, float] = (0.0, 0.0),
        rest_length: float | None = None,
        stiffness: float = 1000.0,
        damping: float = 5.0,
        line_color: tuple[int, int, int, int] = (120, 215, 250, 230),
    ) -> pu.JointHandle | None:
        if self._physics_ready:
            jid = self.physics.add_distance_joint(
                body_a,
                body_b,
                anchor_a=anchor_a,
                anchor_b=anchor_b,
                rest_length=rest_length,
                stiffness=stiffness,
                damping=damping,
            )
            self._created_joints.append(jid)
            if self.joint_lines is not None:
                self.joint_lines.add_link(node_a, node_b, color=line_color)
            return jid

        def _create() -> None:
            jid = self.physics.add_distance_joint(
                body_a,
                body_b,
                anchor_a=anchor_a,
                anchor_b=anchor_b,
                rest_length=rest_length,
                stiffness=stiffness,
                damping=damping,
            )
            self._created_joints.append(jid)
            if self.joint_lines is not None:
                self.joint_lines.add_link(node_a, node_b, color=line_color)

        self._pending_joint_calls.append(_create)
        return None

    @staticmethod
    def start_component(comp: pu.Component) -> None:
        if not comp.is_started:
            comp.on_start()
            comp._started = True

    def _ensure_physics_initialized(self) -> None:
        if self._physics_ready:
            return
        self.sync_hierarchy_and_world_transforms()
        stack = [self.root]
        while stack:
            unit = stack.pop()
            for comp in list(unit.components.values()):
                if not comp.is_started and isinstance(
                    comp, (pu.PhysicsBody, pu.PhysicsArea, pu.PhysicsDebugDraw)
                ):
                    comp.on_start()
                    comp._started = True
            stack.extend(unit.children)
        self._physics_ready = True
        for body, vel, ang_vel in self._pending_velocities:
            if vel != (0.0, 0.0):
                body.velocity = vel
            if ang_vel is not None:
                body.angular_velocity = ang_vel
        self._pending_velocities.clear()
        pending_joints = list(self._pending_joint_calls)
        self._pending_joint_calls.clear()
        for fn in pending_joints:
            fn()
        self.on_physics_ready()

    def update(self, dt: float) -> None:
        now = time.perf_counter()
        self._last_fps = 1.0 / max(1e-6, now - self._last_frame)
        self._last_frame = now

        self._ensure_physics_initialized()

        if not self.imgui.want_capture_keyboard():
            if rl.IsKeyPressed(rl.KEY_ESCAPE):
                self.app_host.running = False
                return
            if rl.IsKeyPressed(rl.KEY_R):
                self.app_host.reset_current()
                return
            if rl.IsKeyPressed(rl.KEY_P):
                self.app_host.set_paused(not self.app_host.paused)
            if rl.IsKeyPressed(rl.KEY_D) and self.debug_draw is not None:
                self.debug_draw.enabled = not self.debug_draw.enabled
            if rl.IsKeyPressed(rl.KEY_LEFT_BRACKET):
                self.app_host.step_example(-1, self.meta.number)
                return
            if rl.IsKeyPressed(rl.KEY_RIGHT_BRACKET):
                self.app_host.step_example(1, self.meta.number)
                return
            if rl.IsKeyPressed(rl.KEY_TAB):
                self._show_inspector = not self._show_inspector

        if not self.imgui.want_capture_mouse():
            mouse = self.one("@Mouse", scope="global")
            if mouse.is_pressed("left"):
                self.on_world_click(mouse.x, mouse.y, right=False)
            elif mouse.is_pressed("right"):
                self.on_world_click(mouse.x, mouse.y, right=True)

        if not self.app_host.paused or self.app_host.stepping_once:
            self.on_update(dt)

    # ------------------------------------------------------------------
    # ImGui Inspector
    # ------------------------------------------------------------------

    def _draw_inspector(self) -> None:
        io = imgui.get_io()
        right_x = max(280.0, io.display_size.x - 12.0)
        if not self._show_inspector:
            imgui.set_next_window_pos(
                imgui.ImVec2(right_x, 12.0), imgui.Cond_.always, imgui.ImVec2(1.0, 0.0)
            )
            flags = (
                imgui.WindowFlags_.no_title_bar
                | imgui.WindowFlags_.always_auto_resize
                | imgui.WindowFlags_.no_move
            )
            if imgui.begin("##PhysicsToggle", None, flags)[0] and imgui.button(
                "Inspector (Tab)"
            ):
                self._show_inspector = True
            imgui.end()
            self.draw_extra_overlay()
            return

        imgui.set_next_window_pos(
            imgui.ImVec2(right_x, 12.0),
            imgui.Cond_.always,
            imgui.ImVec2(1.0, 0.0),
        )
        imgui.set_next_window_size(imgui.ImVec2(304.0, 0.0), imgui.Cond_.always)
        opened, visible = imgui.begin(
            "Inspector###PhysicsInspector",
            True,
            imgui.WindowFlags_.always_auto_resize | imgui.WindowFlags_.no_move,
        )
        if not visible:
            self._show_inspector = False
            imgui.end()
            self.draw_extra_overlay()
            return

        if opened:
            imgui.push_item_width(142.0)
            imgui.text_colored(
                imgui.ImVec4(0.55, 0.78, 1.0, 1.0),
                f"[{self.meta.number:02d}/{len(EXAMPLES)}] "
                f"{self.meta.category.upper()}",
            )
            imgui.text(self.meta.title)
            imgui.text_wrapped(self.meta.summary)
            if self.control_hint:
                imgui.text_colored(
                    imgui.ImVec4(0.75, 0.88, 0.75, 1.0),
                    self.control_hint,
                )

            imgui.separator()

            if imgui.collapsing_header("Solver", imgui.TreeNodeFlags_.none):
                changed_gx, self._grav_x = imgui.drag_float(
                    "Gravity X", self._grav_x, 10.0, -3000.0, 3000.0
                )
                changed_gy, self._grav_y = imgui.drag_float(
                    "Gravity Y", self._grav_y, 10.0, -3000.0, 3000.0
                )
                if changed_gx or changed_gy:
                    self.physics.set_gravity(self._grav_x, self._grav_y)
                changed_it, self._iterations = imgui.slider_int(
                    "Iterations", self._iterations, 1, 16
                )
                if changed_it:
                    self.physics.set_iterations(self._iterations)
                changed_d, self._damping = imgui.slider_float(
                    "Damping", self._damping, 0.0, 1.0, "%.2f"
                )
                if changed_d:
                    self.physics.set_damping(self._damping)

            if self.debug_draw is not None and imgui.collapsing_header(
                "Debug Draw (D)", imgui.TreeNodeFlags_.none
            ):
                _, self.debug_draw.enabled = imgui.checkbox(
                    "Enabled", self.debug_draw.enabled
                )
                _, self.debug_draw.draw_bodies = imgui.checkbox(
                    "Bodies", self.debug_draw.draw_bodies
                )
                imgui.same_line()
                _, self.debug_draw.draw_statics = imgui.checkbox(
                    "Statics", self.debug_draw.draw_statics
                )
                _, self.debug_draw.draw_areas = imgui.checkbox(
                    "Areas", self.debug_draw.draw_areas
                )
                imgui.same_line()
                _, self.debug_draw.draw_contacts = imgui.checkbox(
                    "Contacts", self.debug_draw.draw_contacts
                )
                _, self.debug_draw.draw_aabb = imgui.checkbox(
                    "AABBs", self.debug_draw.draw_aabb
                )
                imgui.same_line()
                _, self.debug_draw.draw_raycasts = imgui.checkbox(
                    "RayCasts", self.debug_draw.draw_raycasts
                )

            if imgui.collapsing_header("Metrics", imgui.TreeNodeFlags_.default_open):
                prof = self.physics.last_step_profile
                total_ms = prof.pre_sync_ms + prof.backend_step_ms + prof.post_sync_ms
                imgui.text(f"FPS: {self._last_fps:5.1f}  |  Step: {total_ms:.2f} ms")
                imgui.text(
                    f"Backend: {prof.backend_step_ms:.2f} ms  |  "
                    f"Arbiters: {prof.arbiter_count}"
                )
                imgui.text(
                    f"Bodies: {self.physics.body_count}  |  "
                    f"Statics: {self.physics.static_count}  |  "
                    f"Areas: {self.physics.area_count}"
                )
                imgui.text(f"Sleeping: {prof.sleeping_body_count}")

            imgui.separator()
            imgui.text_colored(imgui.ImVec4(0.95, 0.82, 0.45, 1.0), "Scene Controls")
            self.draw_controls()
            imgui.pop_item_width()

        imgui.end()
        self.draw_extra_overlay()
