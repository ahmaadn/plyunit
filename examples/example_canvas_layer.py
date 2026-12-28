"""Interactive showcase for the ``CanvasLayer`` node.

Demonstrates:
- Fixed screen-space ``CanvasLayer`` (``follow_viewport=False``) unaffected by
  world ``Camera2D`` movement and zoom
- Layer transform (``offset``, ``rotation``, ``scale``) applied to children
  through ``ShapeRenderer`` and ``render_context.render_transform``
- ``screen_to_layer()`` / ``layer_to_screen()`` coordinate conversion

Controls:
    WASD / Arrow   Pan world camera
    Q / E          Rotate HUD CanvasLayer
    Z / X          Scale HUD CanvasLayer
    R              Reset camera and CanvasLayer transform
    M              Toggle StretchMode (CANVAS_ITEMS vs VIEWPORT)
    F              Toggle fullscreen
    ESC            Quit
"""

from __future__ import annotations

import math

import raylib as rl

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


class WorldGrid(pu.NodeUnit):
    """Reference grid and landmarks in world space."""

    def __init__(self) -> None:
        super().__init__(name="WorldGrid")
        self.layer = LAYER_BACKGROUND

    def get_render_bounds(self) -> tuple[float, float, float, float]:
        return (-640.0, -480.0, 2240.0, 1600.0)

    def draw(self, canvas: Canvas2D) -> None:
        for gx in range(-640, 1600, 80):
            canvas.draw_line(
                start=(gx, -480),
                end=(gx, 1120),
                color=(40, 56, 84, 150),
                thickness=1.0,
            )
        for gy in range(-480, 1120, 80):
            canvas.draw_line(
                start=(-640, gy),
                end=(1600, gy),
                color=(40, 56, 84, 150),
                thickness=1.0,
            )
        for i in range(6):
            angle = i * (math.tau / 6)
            x = WINDOW_W * 0.5 + math.cos(angle) * 220.0
            y = WINDOW_H * 0.5 + math.sin(angle) * 160.0
            canvas.draw_circle(
                center=(x, y),
                radius=28.0,
                color=(70 + i * 28, 150, 255 - i * 20, 235),
            )
        canvas.draw_rectangle(
            rect=(WINDOW_W * 0.5 - 40.0, WINDOW_H * 0.5 - 40.0, 80.0, 80.0),
            color=(255, 190, 80, 235),
            roundness=0.2,
            segments=6,
        )


class HudPanel(pu.NodeUnit):
    """Child attached under ``CanvasLayer``; follows the layer transform."""

    def __init__(self) -> None:
        super().__init__(name="HudPanel")
        self.layer = 10
        # Panel body uses ShapeRenderer so CanvasLayer offset/rotation/scale
        # are applied natively through context.render_transform.
        self.add_component(
            pu.ShapeRenderer(
                pu.RectShapeSpec(width=260.0, height=92.0, roundness=0.18, segments=8),
                fill_color=(28, 40, 62, 230),
                stroke_color=(100, 200, 255, 220),
                stroke_width=2.0,
            )
        )
        # Indicator dot as child node with its own ShapeRenderer
        dot = pu.NodeUnit("HudDot")
        dot.layer = 12
        dot.transform.set_position(30.0, 46.0)
        dot.add_component(
            pu.ShapeRenderer(
                pu.CircleShapeSpec(radius=14.0, segments=24),
                fill_color=(95, 235, 175, 255),
            )
        )
        self.attach(dot)

    def get_render_bounds(self) -> tuple[float, float, float, float]:
        return (0.0, 0.0, 260.0, 92.0)

    def draw(self, canvas: Canvas2D) -> None:
        ctx = self._render_context
        tf = (
            ctx.render_transform
            if ctx is not None and ctx.render_transform is not None
            else self.world_transform_lerp()
        )
        px, py = tf.position
        sx, sy = tf.scale
        rot = tf.rotation
        rad = math.radians(rot)
        cos_r = math.cos(rad)
        sin_r = math.sin(rad)

        def to_screen(lx: float, ly: float) -> tuple[float, float]:
            ux = lx * sx
            uy = ly * sy
            return (px + ux * cos_r - uy * sin_r, py + ux * sin_r + uy * cos_r)

        canvas.draw_text(
            text="CanvasLayer HUD",
            pos=to_screen(56.0, 24.0),
            font_size=max(10, round(20 * sy)),
            color=(230, 244, 255, 255),
        )
        canvas.draw_text(
            text="fixed to viewport",
            pos=to_screen(56.0, 52.0),
            font_size=max(10, round(10 * sy)),
            color=(165, 205, 240, 220),
        )


class CanvasLayerScene(pu.SceneUnit):
    """Combines a moving world camera with an independent ``CanvasLayer``."""

    def __init__(self) -> None:
        super().__init__("CanvasLayerDemo", tags={"main"}, pass_name="world")
        self.camera: pu.Camera2D | None = None
        self.hud_layer: pu.CanvasLayer | None = None

    def on_load(self) -> None:
        self.root.attach(WorldGrid())

        marker = pu.NodeUnit("WorldLabel")
        marker.layer = LAYER_WORLD
        marker.transform.set_position(WINDOW_W * 0.5, WINDOW_H * 0.5 + 62.0)
        marker.get_render_bounds = lambda: (
            WINDOW_W * 0.5 - 170.0,
            WINDOW_H * 0.5 + 56.0,
            340.0,
            24.0,
        )
        marker.draw = lambda canvas: canvas.draw_text(
            text="WORLD SPACE (moves with Camera2D)",
            pos=(WINDOW_W * 0.5 - 190, WINDOW_H * 0.5 + 62),
            font_size=20,
            color=(255, 215, 140, 230),
        )
        self.root.attach(marker)

        # Independent screen-space CanvasLayer
        self.hud_layer = pu.CanvasLayer(
            name="HudLayer",
            layer=LAYER_UI,
            offset=(WINDOW_W - 292.0, 28.0),
            rotation=0.0,
            scale=(1.0, 1.0),
            follow_viewport=False,
            pass_name="ui",
        )
        self.hud_layer.attach(HudPanel())
        self.root.attach(self.hud_layer)

        self.camera = pu.Camera2D(
            name="MainCamera",
            size=(WINDOW_W, WINDOW_H),
            current=True,
            position_smoothing_speed=10.0,
        )
        self.camera.transform.set_position(WINDOW_W * 0.5, WINDOW_H * 0.5)
        self.root.attach(self.camera)
        self.camera.reset_smoothing()


class CanvasLayerApp(pu.App):
    """App showcasing ``CanvasLayer`` transform and coordinate helpers."""

    def on_load(self) -> None:
        setup_default_passes(self.renderer)

        self.input = pu.Input(emit_to_bus=False)
        self.mouse = pu.Mouse()
        self.input.bind_axis(
            "cam_x",
            negative=(pu.KeyBinding(rl.KEY_A), pu.KeyBinding(rl.KEY_LEFT)),
            positive=(pu.KeyBinding(rl.KEY_D), pu.KeyBinding(rl.KEY_RIGHT)),
        )
        self.input.bind_axis(
            "cam_y",
            negative=(pu.KeyBinding(rl.KEY_W), pu.KeyBinding(rl.KEY_UP)),
            positive=(pu.KeyBinding(rl.KEY_S), pu.KeyBinding(rl.KEY_DOWN)),
        )
        self.input.bind_axis(
            "layer_rot",
            negative=(pu.KeyBinding(rl.KEY_Q),),
            positive=(pu.KeyBinding(rl.KEY_E),),
        )
        self.input.bind_axis(
            "layer_scale",
            negative=(pu.KeyBinding(rl.KEY_Z),),
            positive=(pu.KeyBinding(rl.KEY_X),),
        )
        self.input.bind("reset", pu.KeyBinding(rl.KEY_R))
        self.input.bind("toggle_stretch", pu.KeyBinding(rl.KEY_M))
        self.input.bind("toggle_fullscreen", pu.KeyBinding(rl.KEY_F))
        self.input.bind("quit", pu.KeyBinding(rl.KEY_ESCAPE))

        self.text = pu.Text()
        self.text.set_template("ui", "default", size=10)
        self.text["ui"]

        self.scene = CanvasLayerScene()
        self.scene_manager.push(self.scene)

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        if self.input.is_pressed("quit"):
            self.quit()
            return
        if self.input.is_pressed("toggle_stretch"):
            self.window.set_stretch_mode(
                pu.StretchMode.VIEWPORT
                if self.window.stretch_mode is pu.StretchMode.CANVAS_ITEMS
                else pu.StretchMode.CANVAS_ITEMS
            )
        if self.input.is_pressed("toggle_fullscreen"):
            self.window.set_display_mode(
                pu.DisplayMode.WINDOWED
                if self.window.display_mode is pu.DisplayMode.FULLSCREEN
                else pu.DisplayMode.FULLSCREEN
            )
        if self.input.is_pressed("reset"):
            if self.scene.camera is not None:
                self.scene.camera.transform.set_position(WINDOW_W * 0.5, WINDOW_H * 0.5)
                self.scene.camera.reset_smoothing()
            if self.scene.hud_layer is not None:
                self.scene.hud_layer.offset = (WINDOW_W - 292.0, 28.0)
                self.scene.hud_layer.rotation = 0.0
                self.scene.hud_layer.scale = (1.0, 1.0)

        if self.scene.camera is not None:
            dx = self.input.get_axis("cam_x")
            dy = self.input.get_axis("cam_y")
            if dx != 0.0 or dy != 0.0:
                cx, cy = self.scene.camera.transform.local.position
                self.scene.camera.transform.set_position(
                    cx + dx * 260.0 * dt,
                    cy + dy * 260.0 * dt,
                )

        if self.scene.hud_layer is not None:
            rot = self.input.get_axis("layer_rot")
            if rot != 0.0:
                self.scene.hud_layer.rotation += rot * 45.0 * dt
            sc = self.input.get_axis("layer_scale")
            if sc != 0.0:
                s = max(0.5, min(1.8, self.scene.hud_layer.scale[0] + sc * 0.8 * dt))
                self.scene.hud_layer.scale = (s, s)

        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        if self.scene.camera is not None:
            self.scene.camera.update(self.window.unscaled_dt)

        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((14, 18, 28, 255))
        self.scene_manager.render(self.renderer)

        layer_info = ""
        if self.scene.hud_layer is not None:
            mx, my = self.mouse.position
            lx, ly = self.scene.hud_layer.screen_to_layer(mx, my)
            layer_info = (
                f"Layer rot={self.scene.hud_layer.rotation:.1f}deg  "
                f"scale={self.scene.hud_layer.scale[0]:.2f}x\n"
                f"Mouse screen=({mx:.0f}, {my:.0f}) -> layer=({lx:.0f}, {ly:.0f})\n"
            )

        self.text.render(
            f"CanvasLayer Node  [{self.window.stretch_mode.value} | "
            f"{self.window.scale_mode.value}]\n"
            f"{layer_info}"
            "WASD: Pan | Q/E: Rot | Z/X: Scale | M: StretchMode | F: Full | R: Reset",
            pos=(20, 18),
            color=(215, 232, 252, 255),
            pass_name="ui",
            font_size=10,
            layer=LAYER_UI,
            screen_space=True,
        )

        self.renderer.flush_all()
        self.window.end_drawing()


def main() -> None:
    app = pu.init(
        CanvasLayerApp(),
        default_app_config(
            title="CanvasLayer Node Example",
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
