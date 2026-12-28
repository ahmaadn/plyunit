"""Interactive showcase for the ``Path2D`` node and ``Curve2D``.

Demonstrates:
- Closed cubic Bezier ``Curve2D`` wrapped in a ``Path2D`` node
- Moving marker following ``sample_world_position()`` & ``sample_world_tangent()``
- Live closest-point query to the mouse cursor via ``closest_world_point()``

Controls:
    Move mouse   Query closest point on the curve
    SPACE        Pause / resume follower
    ESC          Quit
"""

from __future__ import annotations

import math

import plyunit as pu
from examples._helpers import (
    LAYER_BACKGROUND,
    LAYER_UI,
    LAYER_WORLD,
    default_app_config,
    default_graphics_config,
    setup_default_passes,
)
from plyunit import Canvas2D

WINDOW_W = 960
WINDOW_H = 540


def _build_track_points() -> tuple[pu.CurvePoint2D, ...]:
    return (
        pu.CurvePoint2D(
            position=(-280.0, -90.0),
            in_handle=(-60.0, 95.0),
            out_handle=(80.0, -110.0),
        ),
        pu.CurvePoint2D(
            position=(0.0, -120.0),
            in_handle=(-110.0, 20.0),
            out_handle=(120.0, 50.0),
        ),
        pu.CurvePoint2D(
            position=(280.0, -30.0),
            in_handle=(-60.0, -110.0),
            out_handle=(50.0, 120.0),
        ),
        pu.CurvePoint2D(
            position=(120.0, 150.0),
            in_handle=(120.0, 10.0),
            out_handle=(-130.0, -40.0),
        ),
        pu.CurvePoint2D(
            position=(-180.0, 125.0),
            in_handle=(95.0, 60.0),
            out_handle=(-110.0, -60.0),
        ),
    )


class PathOverlay(pu.NodeUnit):
    """Draws the curve outline, follower arrow, and closest-point query line."""

    def __init__(self, app: Path2DApp) -> None:
        super().__init__(name="PathOverlay")
        self.layer = LAYER_WORLD
        self._app = app

    def get_render_bounds(self) -> tuple[float, float, float, float]:
        return (0.0, 0.0, float(WINDOW_W), float(WINDOW_H))

    def draw(self, canvas: Canvas2D) -> None:
        path = self._app.scene.path
        if path is None:
            return

        total = path.curve.get_baked_length()
        if total <= 0.0:
            return

        # Sample curve polyline in world space
        samples = 96
        pts = [
            path.sample_world_position((i / samples) * total)
            for i in range(samples + 1)
        ]
        for i in range(samples):
            canvas.draw_line(
                start=pts[i],
                end=pts[i + 1],
                color=(85, 195, 255, 220),
                thickness=4.0,
            )

        # Control points
        for cp in self._app.track_points:
            wx, wy = path._local_to_world(cp.position[0], cp.position[1])
            canvas.draw_circle(center=(wx, wy), radius=5.0, color=(255, 220, 110, 220))

        # Closest point from mouse cursor
        mx, my = self._app.mouse.position
        closest = path.closest_world_point((mx, my))
        canvas.draw_line(
            start=(mx, my),
            end=closest,
            color=(255, 120, 150, 180),
            thickness=2.0,
        )
        canvas.draw_circle(center=closest, radius=8.0, color=(255, 110, 145, 255))
        canvas.draw_circle(center=(mx, my), radius=4.5, color=(255, 255, 255, 220))

        # Moving follower oriented along world tangent
        fx, fy = path.sample_world_position(self._app.distance)
        tx, ty = path.sample_world_tangent(self._app.distance)
        nx, ny = -ty, tx
        nose = (fx + tx * 20.0, fy + ty * 20.0)
        left = (fx - tx * 12.0 + nx * 10.0, fy - ty * 12.0 + ny * 10.0)
        right = (fx - tx * 12.0 - nx * 10.0, fy - ty * 12.0 - ny * 10.0)
        canvas.draw_triangle(v1=nose, v2=left, v3=right, color=(105, 250, 175, 255))


class PathScene(pu.SceneUnit):
    """Scene owning the ``Path2D`` node and visual overlay."""

    def __init__(self, app: Path2DApp) -> None:
        super().__init__("Path2DDemo", tags={"main"}, pass_name="world")
        self._app = app
        self.path: pu.Path2D | None = None

    def on_load(self) -> None:
        grid = pu.NodeUnit("BgGrid")
        grid.layer = LAYER_BACKGROUND
        grid.get_render_bounds = lambda: (0.0, 0.0, float(WINDOW_W), float(WINDOW_H))

        def _draw_grid(canvas: Canvas2D) -> None:
            for gx in range(0, WINDOW_W + 1, 60):
                canvas.draw_line(
                    start=(gx, 0),
                    end=(gx, WINDOW_H),
                    color=(32, 42, 64, 120),
                )

        grid.draw = _draw_grid
        self.root.attach(grid)

        self.path = pu.Path2D(
            name="TrackPath",
            curve=pu.Curve2D(
                points=self._app.track_points,
                closed=True,
                bake_interval=6.0,
            ),
        )
        self.path.transform.set_position(WINDOW_W * 0.5, WINDOW_H * 0.52)
        self.root.attach(self.path)

        self.root.attach(PathOverlay(self._app))

        cam = pu.Camera2D(name="MainCamera", size=(WINDOW_W, WINDOW_H), current=True)
        cam.transform.set_position(WINDOW_W * 0.5, WINDOW_H * 0.5)
        self.root.attach(cam)
        cam.reset_smoothing()


class Path2DApp(pu.App):
    """App showcasing ``Path2D`` sampling and closest-point queries."""

    def on_load(self) -> None:
        setup_default_passes(self.renderer)

        self.input = pu.Input(emit_to_bus=False)
        self.mouse = pu.Mouse()
        self.input.bind("toggle_pause", pu.KeyBinding.KEY_SPACE)
        self.input.bind("quit", pu.KeyBinding.KEY_ESCAPE)

        self.text = pu.Text()
        self.text.set_template("ui", "default", size=15)
        self.text["ui"]

        self.distance = 0.0
        self._paused = False
        self.track_points = _build_track_points()

        self.scene = PathScene(self)
        self.scene_manager.push(self.scene)

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        if self.input.is_pressed("quit"):
            self.quit()
            return
        if self.input.is_pressed("toggle_pause"):
            self._paused = not self._paused

        if not self._paused and self.scene.path is not None:
            total = self.scene.path.curve.get_baked_length()
            if total > 0.0:
                self.distance = (self.distance + 190.0 * dt) % total

        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((14, 18, 28, 255))
        self.scene_manager.render(self.renderer)

        dist_str = ""
        if self.scene.path is not None:
            mx, my = self.mouse.position
            cd = self.scene.path.closest_world_distance((mx, my))
            cx, cy = self.scene.path.closest_world_point((mx, my))
            gap = math.hypot(mx - cx, my - cy)
            dist_str = f"closest_dist={cd:.1f}  gap={gap:.1f}px"

        state = "PAUSED" if self._paused else "FOLLOWING"
        self.text.render(
            f"Path2D Node  [{state}]  s={self.distance:.1f}  {dist_str}\n"
            "Move Mouse: Query closest point  |  SPACE: Pause  |  ESC: Quit",
            pos=(20, 18),
            color=(220, 236, 255, 255),
            pass_name="ui",
            font_size=15,
            layer=LAYER_UI,
            screen_space=True,
        )

        self.renderer.flush_all()
        self.window.end_drawing()


def main() -> None:
    app = pu.init(
        Path2DApp(),
        default_app_config(
            title="Path2D Node Example",
            window_width=WINDOW_W,
            window_height=WINDOW_H,
            target_fps=60,
            graphics=default_graphics_config(
                virtual_size=(WINDOW_W, WINDOW_H),
                scale_mode=pu.ScaleMode.LETTERBOX,
                stretch_mode=pu.StretchMode.CANVAS_ITEMS,
                vsync=True,
                msaa_4x=True,
                map_mouse=True,
            ),
        ),
        asset=None,
        animations=None,
    )
    app.run()


if __name__ == "__main__":
    main()
