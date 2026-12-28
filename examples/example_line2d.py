"""Showcase for the ``Line2D`` node (joints, caps, closed loop, gradient, AA).

Displays:
- Sharp, bevel, and round ``joint_mode`` polylines
- None, box, and round ``cap_mode`` segments
- Closed gradient polyline loop
- Live animated sinusoidal ``Line2D`` ribbon

Controls:
    SPACE   Pause / resume wave animation
    A       Toggle antialiased flag on the wave line
    ESC     Quit
"""

from __future__ import annotations

import math

import raylib as rl

import plyunit as pu
from examples._helpers import (
    LAYER_UI,
    LAYER_WORLD,
    default_app_config,
    default_graphics_config,
    setup_default_passes,
)

WINDOW_W = 960
WINDOW_H = 540


def _wave_points(phase: float) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    count = 36
    width = 820.0
    for i in range(count):
        t = i / (count - 1)
        x = (t - 0.5) * width
        y = math.sin(t * math.tau * 2.5 + phase) * 34.0
        pts.append((x, y))
    return pts


class Line2DScene(pu.SceneUnit):
    """Compares ``Line2D`` joint modes, cap modes, gradient, and animation."""

    def __init__(self) -> None:
        super().__init__("Line2DDemo", tags={"main"}, pass_name="world")
        self.wave_line: pu.Line2D | None = None

    def on_load(self) -> None:
        zigzag = [(-80.0, 40.0), (-25.0, -40.0), (25.0, 40.0), (80.0, -40.0)]

        # 1) Joint modes row
        for idx, (mode, col) in enumerate((
            ("sharp", (255, 110, 120, 255)),
            ("bevel", (255, 205, 80, 255)),
            ("round", (100, 225, 185, 255)),
        )):
            line = pu.Line2D(
                name=f"Joint_{mode}",
                points=zigzag,
                width=20.0,
                color=col,
                joint_mode=mode,
                cap_mode="round",
                layer=LAYER_WORLD,
            )
            line.transform.set_position(190.0 + idx * 290.0, 140.0)
            self.root.attach(line)

        # 2) Cap modes row
        segment = [(-80.0, 0.0), (80.0, 0.0)]
        for idx, (cap, col) in enumerate((
            ("none", (150, 175, 255, 255)),
            ("box", (110, 220, 255, 255)),
            ("round", (195, 130, 255, 255)),
        )):
            line = pu.Line2D(
                name=f"Cap_{cap}",
                points=segment,
                width=22.0,
                color=col,
                cap_mode=cap,
                layer=LAYER_WORLD,
            )
            line.transform.set_position(190.0 + idx * 290.0, 275.0)
            self.root.attach(line)

        # 3) Closed hexagon with gradient
        hex_pts = [
            (math.cos(i * math.tau / 6) * 55.0, math.sin(i * math.tau / 6) * 55.0)
            for i in range(6)
        ]
        closed_line = pu.Line2D(
            name="ClosedGradient",
            points=hex_pts,
            width=10.0,
            closed=True,
            joint_mode="round",
            gradient=[
                (255, 90, 130, 255),
                (255, 210, 75, 255),
                (85, 240, 175, 255),
                (80, 185, 255, 255),
            ],
            layer=LAYER_WORLD,
        )
        closed_line.transform.set_position(145.0, 425.0)
        self.root.attach(closed_line)

        # 4) Animated wave polyline with gradient
        self.wave_line = pu.Line2D(
            name="WaveLine",
            points=_wave_points(0.0),
            width=12.0,
            joint_mode="round",
            cap_mode="round",
            antialiased=True,
            gradient=[
                (90, 200, 255, 255),
                (175, 120, 255, 255),
                (255, 110, 165, 255),
            ],
            layer=LAYER_WORLD,
        )
        self.wave_line.transform.set_position(565.0, 425.0)
        self.wave_line.transform.set_scale(0.68, 1.0)
        self.root.attach(self.wave_line)

        cam = pu.Camera2D(name="MainCamera", size=(WINDOW_W, WINDOW_H), current=True)
        cam.transform.set_position(WINDOW_W * 0.5, WINDOW_H * 0.5)
        self.root.attach(cam)
        cam.reset_smoothing()


class Line2DApp(pu.App):
    """App showcasing ``Line2D`` polyline options."""

    def on_load(self) -> None:
        setup_default_passes(self.renderer)

        self.input = pu.Input(emit_to_bus=False)
        self.input.bind("toggle_pause", pu.KeyBinding(rl.KEY_SPACE))
        self.input.bind("toggle_aa", pu.KeyBinding(rl.KEY_A))
        self.input.bind("quit", pu.KeyBinding(rl.KEY_ESCAPE))

        self.text = pu.Text()
        self.text.set_template("ui", "default", size=15)
        self.text["ui"]

        self._time = 0.0
        self._paused = False

        self.scene = Line2DScene()
        self.scene_manager.push(self.scene)

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        if self.input.is_pressed("quit"):
            self.quit()
            return
        if self.input.is_pressed("toggle_pause"):
            self._paused = not self._paused
        if self.input.is_pressed("toggle_aa") and self.scene.wave_line is not None:
            self.scene.wave_line.antialiased = not self.scene.wave_line.antialiased

        if not self._paused:
            self._time += dt
            if self.scene.wave_line is not None:
                self.scene.wave_line.set_points(_wave_points(self._time * 3.0))

        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((16, 18, 28, 255))
        self.scene_manager.render(self.renderer)

        aa = self.scene.wave_line.antialiased if self.scene.wave_line else False
        self.text.render(
            f"Line2D Node  |  AA: {'ON' if aa else 'OFF'}  |  "
            "SPACE: Pause  |  A: Toggle AA  |  ESC: Quit",
            pos=(20, 18),
            color=(220, 234, 252, 255),
            pass_name="ui",
            font_size=15,
            layer=LAYER_UI,
            screen_space=True,
        )
        labels = [
            ("joint_mode='sharp'", 118, 200),
            ("joint_mode='bevel'", 410, 200),
            ("joint_mode='round'", 700, 200),
            ("cap_mode='none'", 126, 306),
            ("cap_mode='box'", 420, 306),
            ("cap_mode='round'", 704, 306),
            ("closed=True + gradient", 62, 495),
            ("animated gradient wave", 480, 495),
        ]
        for text, x, y in labels:
            self.text.render(
                text,
                pos=(x, y),
                color=(180, 205, 235, 220),
                pass_name="ui",
                font_size=15,
                layer=LAYER_UI,
                screen_space=True,
            )

        self.renderer.flush_all()
        self.window.end_drawing()


def main() -> None:
    app = pu.init(
        Line2DApp(),
        default_app_config(
            title="Line2D Node Example",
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
