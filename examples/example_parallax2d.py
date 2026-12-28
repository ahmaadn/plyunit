"""Interactive showcase for the ``Parallax2D`` node.

Demonstrates multi-layer camera-relative scroll scaling, ``autoscroll``, and
horizontal tiling (``repeat_size`` + ``repeat_times``).

Controls:
    WASD / Arrow   Pan camera horizontally / vertically
    SPACE          Toggle auto-pan camera
    R              Reset camera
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


class StarTile(pu.NodeUnit):
    """Repeating distant starfield tile."""

    def __init__(self) -> None:
        super().__init__(name="StarTile")
        self.layer = LAYER_BACKGROUND

    def draw(self, canvas: Canvas2D) -> None:
        for i in range(18):
            x = (i * 97) % 480 - 240
            y = (i * 71) % 300 - 150
            r = 1.5 + (i % 3) * 0.8
            canvas.draw_circle(center=(x, y), radius=r, color=(210, 228, 255, 200))


class CloudTile(pu.NodeUnit):
    """Drifting cloud silhouette driven by ``autoscroll``."""

    def __init__(self) -> None:
        super().__init__(name="CloudTile")
        self.layer = LAYER_BACKGROUND + 10

    def draw(self, canvas: Canvas2D) -> None:
        for cx, cy, rw in ((-140, -110, 62), (120, -70, 50)):
            canvas.draw_ellipse(
                center=(cx, cy),
                radius_h=rw,
                radius_v=20,
                color=(165, 200, 240, 85),
            )
            canvas.draw_ellipse(
                center=(cx + 28, cy - 10),
                radius_h=rw * 0.65,
                radius_v=18,
                color=(190, 220, 255, 95),
            )


class MountainTile(pu.NodeUnit):
    """Repeating mountain ridge tile."""

    def __init__(
        self,
        *,
        layer: int,
        base_y: float,
        height: float,
        color: tuple[int, int, int, int],
    ) -> None:
        super().__init__(name="MountainTile")
        self.layer = layer
        self._base_y = base_y
        self._height = height
        self._color = color

    def draw(self, canvas: Canvas2D) -> None:
        w = 480.0
        canvas.draw_triangle(
            v1=(-w * 0.5, self._base_y),
            v2=(-w * 0.12, self._base_y - self._height),
            v3=(w * 0.2, self._base_y),
            color=self._color,
        )
        canvas.draw_triangle(
            v1=(-w * 0.05, self._base_y),
            v2=(w * 0.28, self._base_y - self._height * 0.82),
            v3=(w * 0.52, self._base_y),
            color=self._color,
        )
        canvas.draw_rectangle(
            rect=(-w * 0.5, self._base_y, w, 240.0),
            color=self._color,
        )


class ForegroundMarkers(pu.NodeUnit):
    """True world-space pillars at scroll_scale=1.0 for depth reference."""

    def __init__(self) -> None:
        super().__init__(name="ForegroundMarkers")
        self.layer = LAYER_WORLD

    def draw(self, canvas: Canvas2D) -> None:
        for gx in range(-1920, 2400, 180):
            canvas.draw_rectangle(
                rect=(gx - 10, 120, 20, 140),
                color=(90, 200, 165, 225),
                roundness=0.2,
                segments=4,
            )
            canvas.draw_circle(
                center=(gx, 114),
                radius=14,
                color=(255, 215, 110, 235),
            )
        canvas.draw_rectangle(
            rect=(-2400, 220, 4800, 320),
            color=(24, 42, 48, 255),
        )


class ParallaxScene(pu.SceneUnit):
    """Layers sky, clouds, far mountains, near hills, and foreground world."""

    def __init__(self) -> None:
        super().__init__("ParallaxDemo", tags={"main"}, pass_name="world")
        self.camera: pu.Camera2D | None = None
        self.far_layer: pu.Parallax2D | None = None

    def on_load(self) -> None:
        # Distant stars (scroll very slowly)
        stars = pu.Parallax2D(
            name="Stars",
            scroll_scale=(0.12, 0.08),
            repeat_size=(480.0, 0.0),
            repeat_times=3,
        )
        stars.attach(StarTile())
        self.root.attach(stars)

        # Autoscrolling clouds
        clouds = pu.Parallax2D(
            name="Clouds",
            scroll_scale=(0.25, 0.12),
            autoscroll=(38.0, 0.0),
            repeat_size=(480.0, 0.0),
            repeat_times=3,
        )
        clouds.attach(CloudTile())
        self.root.attach(clouds)

        # Far mountains
        self.far_layer = pu.Parallax2D(
            name="FarMountains",
            scroll_scale=(0.35, 0.2),
            repeat_size=(480.0, 0.0),
            repeat_times=3,
        )
        self.far_layer.attach(
            MountainTile(
                layer=LAYER_BACKGROUND + 20,
                base_y=120.0,
                height=190.0,
                color=(40, 58, 92, 255),
            )
        )
        self.root.attach(self.far_layer)

        # Near hills
        near = pu.Parallax2D(
            name="NearHills",
            scroll_scale=(0.65, 0.35),
            repeat_size=(480.0, 0.0),
            repeat_times=3,
        )
        near.attach(
            MountainTile(
                layer=LAYER_BACKGROUND + 40,
                base_y=180.0,
                height=120.0,
                color=(32, 74, 86, 255),
            )
        )
        self.root.attach(near)

        # World-space foreground (1:1 camera movement)
        self.root.attach(ForegroundMarkers())

        self.camera = pu.Camera2D(
            name="MainCamera",
            size=(WINDOW_W, WINDOW_H),
            current=True,
            position_smoothing_speed=8.0,
        )
        self.camera.transform.set_position(0.0, 0.0)
        self.root.attach(self.camera)
        self.camera.reset_smoothing()


class ParallaxApp(pu.App):
    """App showcasing ``Parallax2D`` depth layers."""

    def on_load(self) -> None:
        setup_default_passes(self.renderer)

        self.input = pu.Input(emit_to_bus=False)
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
        self.input.bind("toggle_auto", pu.KeyBinding(rl.KEY_SPACE))
        self.input.bind("reset", pu.KeyBinding(rl.KEY_R))
        self.input.bind("quit", pu.KeyBinding(rl.KEY_ESCAPE))

        self.text = pu.Text()
        self.text.set_template("ui", "default", size=15)
        self.text["ui"]

        self._auto = True
        self._time = 0.0

        self.scene = ParallaxScene()
        self.scene_manager.push(self.scene)

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        if self.input.is_pressed("quit"):
            self.quit()
            return
        if self.input.is_pressed("toggle_auto"):
            self._auto = not self._auto
        if self.input.is_pressed("reset") and self.scene.camera is not None:
            self.scene.camera.transform.set_position(0.0, 0.0)
            self.scene.camera.reset_smoothing()

        dx = self.input.get_axis("cam_x")
        dy = self.input.get_axis("cam_y")
        if self.scene.camera is not None:
            if dx != 0.0 or dy != 0.0:
                self._auto = False
                cx, cy = self.scene.camera.transform.local.position
                self.scene.camera.transform.set_position(
                    cx + dx * 280.0 * dt,
                    max(-160.0, min(120.0, cy + dy * 180.0 * dt)),
                )
            elif self._auto:
                self._time += dt
                self.scene.camera.transform.set_position(
                    self._time * 120.0,
                    math.sin(self._time * 0.7) * 32.0,
                )

        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        if self.scene.camera is not None:
            self.scene.camera.update(self.window.unscaled_dt)

        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((12, 18, 34, 255))
        self.scene_manager.render(self.renderer)

        cam_pos = (
            self.scene.camera.transform.world.position
            if self.scene.camera is not None
            else (0.0, 0.0)
        )
        mode = "AUTO-PAN" if self._auto else "MANUAL"
        self.text.render(
            f"Parallax2D Node  [{mode}]  cam=({cam_pos[0]:.0f}, {cam_pos[1]:.0f})\n"
            "WASD/Arrows: Pan | SPACE: Auto-pan | R: Reset | ESC: Quit",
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
        ParallaxApp(),
        default_app_config(
            title="Parallax2D Node Example",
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
