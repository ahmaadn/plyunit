"""25 — Archimedes Buoyancy Tank Scene (PhysicsArea + Exact Shape Clipping)."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import SIDEBAR_WIDTH, WORLD_WIDTH, PhysicsExampleScene
from plyunit.rendering.canvas import Canvas2D

_GRID_COLOR = (28, 38, 56, 255)
_TANK_WALL_COLOR = (224, 236, 248, 255)
_WATER_FILL = (28, 86, 114, 150)
_WATER_SURFACE = (102, 198, 224, 210)
_LIGHT_FILL = (246, 146, 86, 245)
_LIGHT_BORDER = (255, 222, 196, 255)
_HEAVY_FILL = (138, 174, 226, 245)
_HEAVY_BORDER = (218, 232, 252, 255)
_MASS_SCALE = 0.001

_TANK_LEFT = 330.0
_TANK_RIGHT = 1210.0
_TANK_TOP = 64.0
_TANK_BOTTOM = 682.0


def _clip_polygon_below_y(
    verts: list[tuple[float, float]], surface_y: float
) -> list[tuple[float, float]]:
    """Sutherland-Hodgman clip keeping vertices where ``y >= surface_y``."""
    if not verts:
        return []
    out: list[tuple[float, float]] = []
    n = len(verts)
    for i in range(n):
        a = verts[i]
        b = verts[(i + 1) % n]
        a_in = a[1] >= surface_y
        b_in = b[1] >= surface_y
        if a_in and b_in:
            out.append(b)
        elif a_in and not b_in:
            dy = b[1] - a[1]
            t = (surface_y - a[1]) / dy if abs(dy) > 1e-8 else 0.0
            out.append((a[0] + (b[0] - a[0]) * t, surface_y))
        elif not a_in and b_in:
            dy = b[1] - a[1]
            t = (surface_y - a[1]) / dy if abs(dy) > 1e-8 else 0.0
            out.append((a[0] + (b[0] - a[0]) * t, surface_y))
            out.append(b)
    return out


def _polygon_area_centroid(
    verts: list[tuple[float, float]],
) -> tuple[float, tuple[float, float]]:
    """Return ``(area, (cx, cy))`` for a simple polygon."""
    n = len(verts)
    if n < 3:
        return 0.0, (0.0, 0.0)
    twice_area = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(n):
        x0, y0 = verts[i]
        x1, y1 = verts[(i + 1) % n]
        cross = x0 * y1 - x1 * y0
        twice_area += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    area = abs(twice_area) * 0.5
    if area < 1e-6:
        avg_x = sum(v[0] for v in verts) / n
        avg_y = sum(v[1] for v in verts) / n
        return 0.0, (avg_x, avg_y)
    inv = 1.0 / (3.0 * twice_area)
    return area, (cx * inv, cy * inv)


def _circle_submerged(
    cx: float, cy: float, r: float, surface_y: float
) -> tuple[float, tuple[float, float]]:
    """Return submerged ``(area, (centroid_x, centroid_y))`` for ``y >= surface_y``."""
    full_area = math.pi * r * r
    if cy - r >= surface_y:
        return full_area, (cx, cy)
    if cy + r <= surface_y:
        return 0.0, (cx, cy)
    h = (cy + r) - surface_y
    cos_a = max(-1.0, min(1.0, (r - h) / r))
    alpha = math.acos(cos_a)
    sin_a = math.sin(alpha)
    area = r * r * (alpha - sin_a * cos_a)
    if area < 1e-6:
        return 0.0, (cx, cy)
    # Centroid sits below circle center (+Y in screen space)
    dy = (2.0 * (r**3) * (sin_a**3)) / (3.0 * area)
    return area, (cx, cy + dy)


def _local_shape_area(shape: pu.PhysicsShape) -> float:
    if isinstance(shape, pu.CircleShape):
        return math.pi * shape.radius * shape.radius
    if isinstance(shape, pu.BoxShape):
        return shape.width * shape.height
    if isinstance(shape, pu.PolygonShape):
        area, _ = _polygon_area_centroid(list(shape.vertices))
        return max(1.0, area)
    return 1.0


def _shape_world_verts(
    shape: pu.BoxShape | pu.PolygonShape,
    bx: float,
    by: float,
    brot_deg: float,
) -> list[tuple[float, float]]:
    rad = math.radians(brot_deg)
    cos_r = math.cos(rad)
    sin_r = math.sin(rad)
    ox, oy = shape.offset
    if isinstance(shape, pu.BoxShape):
        hw = shape.width * 0.5
        hh = shape.height * 0.5
        local = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
    else:
        local = list(shape.vertices)
    out: list[tuple[float, float]] = []
    for lx, ly in local:
        px = ox + lx
        py = oy + ly
        out.append((bx + px * cos_r - py * sin_r, by + px * sin_r + py * cos_r))
    return out


def _submerged_info(
    shape: pu.PhysicsShape,
    bx: float,
    by: float,
    brot_deg: float,
    surface_y: float,
) -> tuple[float, tuple[float, float]]:
    if isinstance(shape, pu.CircleShape):
        rad = math.radians(brot_deg)
        ox, oy = shape.offset
        wx = bx + ox * math.cos(rad) - oy * math.sin(rad)
        wy = by + ox * math.sin(rad) + oy * math.cos(rad)
        return _circle_submerged(wx, wy, shape.radius, surface_y)
    if isinstance(shape, (pu.BoxShape, pu.PolygonShape)):
        world_verts = _shape_world_verts(shape, bx, by, brot_deg)
        clipped = _clip_polygon_below_y(world_verts, surface_y)
        return _polygon_area_centroid(clipped)
    return 0.0, (bx, by)


@dataclass(slots=True)
class _BuoyantEntry:
    node: pu.NodeUnit
    body: pu.PhysicsBody
    density: float
    total_area: float


class _FilledShapeVisual(pu.Component):
    """Draw solid filled circles, boxes, and convex polygons with crisp borders."""

    def __init__(
        self,
        body: pu.PhysicsBody,
        *,
        fill: tuple[int, int, int, int],
        border: tuple[int, int, int, int],
    ) -> None:
        super().__init__(name="FilledShapeVisual")
        self._body = body
        self._fill = fill
        self._border = border

    def on_attach(self) -> None:
        if self.unit is not None:
            self.unit.draw = self.draw
            self.unit.enable_custom_draw()

    def draw(self, canvas: Canvas2D) -> None:
        if self.unit is None:
            return
        world = self.unit.world_transform_lerp()
        bx, by = world.position
        rot = world.rotation
        rad = math.radians(rot)
        cos_r = math.cos(rad)
        sin_r = math.sin(rad)
        for shape in self._body.shapes:
            if isinstance(shape, pu.CircleShape):
                ox, oy = shape.offset
                cx = bx + ox * cos_r - oy * sin_r
                cy = by + ox * sin_r + oy * cos_r
                canvas.draw_circle(
                    center=(cx, cy), radius=shape.radius, color=self._fill
                )
                canvas.draw_circle(
                    center=(cx, cy),
                    radius=shape.radius,
                    border_color=self._border,
                    outline_only=True,
                    thickness=1.4,
                )
                canvas.draw_line(
                    start=(cx, cy),
                    end=(cx + cos_r * shape.radius, cy + sin_r * shape.radius),
                    color=self._border,
                    thickness=1.2,
                )
            elif isinstance(shape, pu.BoxShape):
                ox, oy = shape.offset
                wx = bx + ox * cos_r - oy * sin_r
                wy = by + ox * sin_r + oy * cos_r
                canvas.draw_rectangle(
                    rect=(wx, wy, shape.width, shape.height),
                    color=self._fill,
                    border_color=self._border,
                    thickness=1.4,
                    rotation=rot,
                    origin=(shape.width * 0.5, shape.height * 0.5),
                )
            elif isinstance(shape, pu.PolygonShape) and len(shape.vertices) >= 3:
                pts = _shape_world_verts(shape, bx, by, rot)
                # Ensure triangles are CCW in raylib screen space for culling
                twice_a = sum(
                    pts[i][0] * pts[(i + 1) % len(pts)][1]
                    - pts[(i + 1) % len(pts)][0] * pts[i][1]
                    for i in range(len(pts))
                )
                tri_pts = list(reversed(pts)) if twice_a > 0.0 else pts
                p0 = tri_pts[0]
                for i in range(1, len(tri_pts) - 1):
                    canvas.draw_triangle(
                        v1=p0,
                        v2=tri_pts[i],
                        v3=tri_pts[i + 1],
                        color=self._fill,
                    )
                for i in range(len(pts)):
                    canvas.draw_line(
                        start=pts[i],
                        end=pts[(i + 1) % len(pts)],
                        color=self._border,
                        thickness=1.4,
                    )


class BuoyancyScene(PhysicsExampleScene):
    """Floating and sinking shapes driven by Archimedes buoyancy inside PhysicsArea."""

    default_gravity = (0.0, 900.0)
    control_hint = "LMB: Spawn shape at cursor"
    persisted_attrs = (
        "_fluid_density",
        "_water_surface_y",
        "_linear_drag",
        "_angular_drag",
        "_spawn_preset",
    )

    def build_scene(self) -> None:
        self._fluid_density = 1.0
        self._water_surface_y = 430.0
        self._linear_drag = 2.4
        self._angular_drag = 2.0
        self._spawn_preset = (
            0  # 0=Wood(0.45), 1=Cork(0.25), 2=Neutral(1.0), 3=Stone(2.2)
        )
        self.restore_controls()

        self._rng = random.Random(42)
        self._entries: dict[pu.PhysicsBody, _BuoyantEntry] = {}
        self._water_area: pu.PhysicsArea | None = None
        self._water_node: pu.NodeUnit | None = None
        self._frame_count = 0
        self._sim_time = 0.0

        # Background grid
        grid_node = pu.NodeUnit(name="BuoyancyGrid")
        grid_node.layer = 10
        grid_node.draw = self._draw_grid
        grid_node.enable_custom_draw()
        self.root.attach(grid_node)

        # Open-top tank walls (thin solid physics statics + crisp white visual walls)
        tank_w = _TANK_RIGHT - _TANK_LEFT
        tank_h = _TANK_BOTTOM - _TANK_TOP
        wall_t = 12.0
        self.physics.add_static(
            pu.StaticBody(
                position=(_TANK_LEFT - wall_t * 0.5, (_TANK_TOP + _TANK_BOTTOM) * 0.5),
                shapes=[pu.BoxShape(width=wall_t, height=tank_h, friction=0.5)],
            )
        )
        self.physics.add_static(
            pu.StaticBody(
                position=(_TANK_RIGHT + wall_t * 0.5, (_TANK_TOP + _TANK_BOTTOM) * 0.5),
                shapes=[pu.BoxShape(width=wall_t, height=tank_h, friction=0.5)],
            )
        )
        self.physics.add_static(
            pu.StaticBody(
                position=(
                    (_TANK_LEFT + _TANK_RIGHT) * 0.5,
                    _TANK_BOTTOM + wall_t * 0.5,
                ),
                shapes=[
                    pu.BoxShape(
                        width=tank_w + wall_t * 2.0, height=wall_t, friction=0.6
                    )
                ],
            )
        )

        walls_vis = pu.NodeUnit(name="TankWalls")
        walls_vis.layer = 200
        walls_vis.draw = self._draw_tank
        walls_vis.enable_custom_draw()
        self.root.attach(walls_vis)

        # Water sensor volume (PhysicsArea)
        self._create_water_area()

        water_vis = pu.NodeUnit(name="WaterOverlay")
        water_vis.layer = 300
        water_vis.draw = self._draw_water
        water_vis.enable_custom_draw()
        self.root.attach(water_vis)

        # Initial mix matching floating wood/cork + sinking stone/metal
        self._spawn_initial_mix()

    def _create_water_area(self) -> None:
        water_h = max(20.0, _TANK_BOTTOM - self._water_surface_y)
        center_x = (_TANK_LEFT + _TANK_RIGHT) * 0.5
        center_y = self._water_surface_y + water_h * 0.5
        water_shape = pu.BoxShape(
            width=_TANK_RIGHT - _TANK_LEFT,
            height=water_h,
            friction=0.0,
            is_sensor=True,
        )
        if self._water_node is not None and self._water_area is not None:
            self._water_node.transform.set_position(center_x, center_y)
            self._water_area.shapes = [water_shape]
            if self._water_area._registered:
                self.physics.sync_area_shapes(self._water_area)
            return
        node = pu.NodeUnit(name="WaterArea")
        node.transform.set_position(center_x, center_y)
        area = pu.PhysicsArea(name="WaterArea")
        area.add_shape(water_shape)
        node.add_component(area)
        self.root.attach(node)
        self._water_node = node
        self._water_area = area

    def _spawn_buoyant(
        self,
        shape: pu.PhysicsShape,
        x: float,
        y: float,
        *,
        density: float,
        rotation: float = 0.0,
        start_now: bool = False,
    ) -> None:
        area = _local_shape_area(shape)
        mass = max(0.05, area * density * _MASS_SCALE)
        is_heavy = density > self._fluid_density * 1.1
        fill = _HEAVY_FILL if is_heavy else _LIGHT_FILL
        border = _HEAVY_BORDER if is_heavy else _LIGHT_BORDER

        node = pu.NodeUnit(name="BuoyantBody")
        node.layer = 150
        node.transform.set_position(x, y)
        node.transform.set_rotation(rotation)
        body = pu.PhysicsBody(body_type=pu.BodyType.DYNAMIC, mass=mass)
        body.add_shape(shape)
        node.add_component(body)
        node.add_component(_FilledShapeVisual(body, fill=fill, border=border))
        self.root.attach(node)
        if start_now:
            self.sync_hierarchy_and_world_transforms()
            self.start_component(body)
        self._entries[body] = _BuoyantEntry(
            node=node, body=body, density=density, total_area=area
        )

    def _random_shape(self) -> pu.PhysicsShape:
        kind = self._rng.randint(0, 4)
        if kind == 0:
            r = self._rng.uniform(14.0, 26.0)
            return pu.CircleShape(radius=r, friction=0.4, elasticity=0.1)
        if kind == 1:
            w = self._rng.uniform(28.0, 62.0)
            h = self._rng.uniform(14.0, 38.0)
            return pu.BoxShape(width=w, height=h, friction=0.5, elasticity=0.1)
        if kind == 2:
            s = self._rng.uniform(34.0, 56.0)
            return pu.BoxShape(width=s, height=s, friction=0.5, elasticity=0.1)
        if kind == 3:
            s = self._rng.uniform(18.0, 28.0)
            return pu.PolygonShape(
                vertices=[(-s, s * 0.7), (s, s * 0.7), (0.0, -s)],
                friction=0.5,
                elasticity=0.1,
            )
        w = self._rng.uniform(16.0, 26.0)
        h = self._rng.uniform(14.0, 24.0)
        return pu.PolygonShape(
            vertices=[(-w, -h * 0.4), (w * 0.7, -h), (w, h * 0.6), (-w * 0.5, h)],
            friction=0.5,
            elasticity=0.1,
        )

    def _spawn_initial_mix(self) -> None:
        # Floating light bodies (planks, boxes, circles, triangles, quads)
        specs: list[tuple[pu.PhysicsShape, float, float, float, float]] = [
            (
                pu.BoxShape(width=72.0, height=18.0, friction=0.5),
                480.0,
                240.0,
                0.45,
                5.0,
            ),
            (
                pu.BoxShape(width=58.0, height=34.0, friction=0.5),
                575.0,
                210.0,
                0.55,
                -8.0,
            ),
            (
                pu.PolygonShape(
                    vertices=[(-24.0, 14.0), (24.0, 14.0), (0.0, -22.0)],
                    friction=0.5,
                ),
                665.0,
                250.0,
                0.42,
                14.0,
            ),
            (pu.CircleShape(radius=22.0, friction=0.4), 740.0, 220.0, 0.50, 0.0),
            (
                pu.PolygonShape(
                    vertices=[
                        (-26.0, -8.0),
                        (14.0, -20.0),
                        (26.0, 14.0),
                        (-12.0, 20.0),
                    ],
                    friction=0.5,
                ),
                825.0,
                235.0,
                0.48,
                -10.0,
            ),
            (
                pu.BoxShape(width=46.0, height=28.0, friction=0.5),
                905.0,
                205.0,
                0.52,
                12.0,
            ),
            (pu.CircleShape(radius=24.0, friction=0.4), 980.0, 240.0, 0.46, 0.0),
            (
                pu.BoxShape(width=56.0, height=56.0, friction=0.5),
                1060.0,
                215.0,
                0.58,
                38.0,
            ),
            (
                pu.BoxShape(width=64.0, height=16.0, friction=0.5),
                1140.0,
                260.0,
                0.40,
                -6.0,
            ),
            # Neutral density (hovers slowly mid-water)
            (pu.CircleShape(radius=14.0, friction=0.4), 815.0, 315.0, 1.0, 0.0),
            # Heavy sinking bodies (light blue)
            (
                pu.BoxShape(width=82.0, height=20.0, friction=0.6),
                495.0,
                320.0,
                1.85,
                -18.0,
            ),
            (pu.CircleShape(radius=26.0, friction=0.4), 580.0, 340.0, 2.2, 0.0),
            (pu.CircleShape(radius=20.0, friction=0.4), 630.0, 330.0, 2.0, 0.0),
            (pu.CircleShape(radius=28.0, friction=0.4), 690.0, 345.0, 2.3, 0.0),
            (
                pu.BoxShape(width=76.0, height=18.0, friction=0.6),
                860.0,
                520.0,
                2.1,
                0.0,
            ),
            (pu.CircleShape(radius=18.0, friction=0.4), 880.0, 480.0, 2.2, 0.0),
        ]
        for shape, x, y, density, rot in specs:
            self._spawn_buoyant(shape, x, y, density=density, rotation=rot)

    def _draw_grid(self, canvas: Canvas2D) -> None:
        step = 56.0
        x = SIDEBAR_WIDTH
        while x <= WORLD_WIDTH:
            canvas.draw_line(
                start=(x, 0.0), end=(x, 720.0), color=_GRID_COLOR, thickness=1.0
            )
            x += step
        y = 0.0
        while y <= 720.0:
            canvas.draw_line(
                start=(SIDEBAR_WIDTH, y),
                end=(WORLD_WIDTH, y),
                color=_GRID_COLOR,
                thickness=1.0,
            )
            y += step

    def _draw_tank(self, canvas: Canvas2D) -> None:
        canvas.draw_line(
            start=(_TANK_LEFT, _TANK_TOP),
            end=(_TANK_LEFT, _TANK_BOTTOM),
            color=_TANK_WALL_COLOR,
            thickness=2.0,
        )
        canvas.draw_line(
            start=(_TANK_RIGHT, _TANK_TOP),
            end=(_TANK_RIGHT, _TANK_BOTTOM),
            color=_TANK_WALL_COLOR,
            thickness=2.0,
        )
        canvas.draw_line(
            start=(_TANK_LEFT, _TANK_BOTTOM),
            end=(_TANK_RIGHT, _TANK_BOTTOM),
            color=_TANK_WALL_COLOR,
            thickness=2.0,
        )

    def _draw_water(self, canvas: Canvas2D) -> None:
        water_h = max(0.0, _TANK_BOTTOM - self._water_surface_y)
        if water_h <= 0.0:
            return
        canvas.draw_rectangle(
            rect=(_TANK_LEFT, self._water_surface_y, _TANK_RIGHT - _TANK_LEFT, water_h),
            color=_WATER_FILL,
        )
        canvas.draw_line(
            start=(_TANK_LEFT, self._water_surface_y),
            end=(_TANK_RIGHT, self._water_surface_y),
            color=_WATER_SURFACE,
            thickness=1.8,
        )

    def on_update(self, dt: float) -> None:
        self._frame_count += 1
        self._sim_time += dt
        if self._water_area is None:
            return
        gx, gy = self.physics.gravity
        surface_y = self._water_surface_y

        for body in self._water_area.get_overlapping_bodies():
            entry = self._entries.get(body)
            if entry is None or body._physics_handle is None:
                continue
            world = entry.node.transform.world
            bx, by = world.position
            brot = world.rotation

            total_sub_area = 0.0
            weighted_cx = 0.0
            weighted_cy = 0.0
            for shape in body.shapes:
                area, (cx, cy) = _submerged_info(shape, bx, by, brot, surface_y)
                if area > 0.0:
                    total_sub_area += area
                    weighted_cx += cx * area
                    weighted_cy += cy * area
            if total_sub_area <= 1e-4:
                continue

            sub_cx = weighted_cx / total_sub_area
            sub_cy = weighted_cy / total_sub_area
            displaced_mass = total_sub_area * self._fluid_density * _MASS_SCALE
            sub_ratio = min(1.0, total_sub_area / max(1e-4, entry.total_area))

            # Archimedes buoyancy opposite gravity at submerged centroid
            ix = -gx * displaced_mass * dt
            iy = -gy * displaced_mass * dt
            body.apply_impulse_at_point(ix, iy, sub_cx, sub_cy)

            # Hydrodynamic linear & angular drag scaled by submerged fraction
            vx, vy = body.velocity
            drag_lin = math.exp(-self._linear_drag * sub_ratio * dt)
            body.velocity = (vx * drag_lin, vy * drag_lin)
            drag_ang = math.exp(-self._angular_drag * sub_ratio * dt)
            body.angular_velocity = body.angular_velocity * drag_ang

    def _preset_density(self) -> float:
        return (0.45, 0.25, 1.0, 2.2)[self._spawn_preset]

    def on_world_click(self, x: float, y: float, *, right: bool) -> None:
        _ = right
        if not (
            _TANK_LEFT + 30.0 <= x <= _TANK_RIGHT - 30.0 and y < _TANK_BOTTOM - 20.0
        ):
            return
        self._spawn_buoyant(
            self._random_shape(),
            x,
            y,
            density=self._preset_density(),
            rotation=self._rng.uniform(-35.0, 35.0),
            start_now=True,
        )

    def draw_controls(self) -> None:
        imgui.text(f"Frame {self._frame_count}  /  {self._sim_time:.2f} s")
        _, self._fluid_density = imgui.slider_float(
            "Fluid Density", self._fluid_density, 0.2, 2.6, "%.2f"
        )
        changed_wl, self._water_surface_y = imgui.slider_float(
            "Water Level", self._water_surface_y, 200.0, 610.0, "%.0f px"
        )
        if changed_wl:
            self._create_water_area()
        _, self._linear_drag = imgui.slider_float(
            "Linear Drag", self._linear_drag, 0.0, 6.0, "%.2f"
        )
        _, self._angular_drag = imgui.slider_float(
            "Angular Drag", self._angular_drag, 0.0, 6.0, "%.2f"
        )
        imgui.separator()
        imgui.text("Spawn Density (LMB):")
        _, self._spawn_preset = imgui.radio_button("Wood 0.45", self._spawn_preset, 0)
        imgui.same_line()
        _, self._spawn_preset = imgui.radio_button("Cork 0.25", self._spawn_preset, 1)
        _, self._spawn_preset = imgui.radio_button("Neutral 1.0", self._spawn_preset, 2)
        imgui.same_line()
        _, self._spawn_preset = imgui.radio_button("Stone 2.2", self._spawn_preset, 3)
        if imgui.button("Drop 6 Shapes"):
            for _ in range(6):
                self._spawn_buoyant(
                    self._random_shape(),
                    self._rng.uniform(_TANK_LEFT + 70.0, _TANK_RIGHT - 70.0),
                    self._rng.uniform(120.0, 220.0),
                    density=self._preset_density(),
                    rotation=self._rng.uniform(-35.0, 35.0),
                    start_now=True,
                )
        imgui.same_line()
        if imgui.button("Reset Tank"):
            self.app_host.reset_current()
