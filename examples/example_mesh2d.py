"""Showcase for the ``Mesh2D`` component (indexed triangles & dynamic strip).

Demonstrates:
- Indexed triangle fan star with per-vertex RGBA colors
- Textured quad mesh using a procedural checkerboard ``Texture2D``
- Animated ``triangle_strip`` wave ribbon updated via ``update_positions()``

Controls:
    SPACE   Pause / resume animation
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
WAVE_SEGMENTS = 24


def _build_star_mesh(
    points: int, outer_r: float, inner_r: float
) -> tuple[list[tuple[float, float]], list[tuple[int, int, int, int]], list[int]]:
    positions: list[tuple[float, float]] = [(0.0, 0.0)]
    colors: list[tuple[int, int, int, int]] = [(255, 255, 255, 255)]
    indices: list[int] = []
    ring_count = points * 2
    for i in range(ring_count):
        angle = (i / ring_count) * math.tau - math.pi * 0.5
        r = outer_r if i % 2 == 0 else inner_r
        positions.append((math.cos(angle) * r, math.sin(angle) * r))
        if i % 2 == 0:
            colors.append((255, 195, 70, 255))
        else:
            colors.append((255, 85, 130, 255))
    for i in range(ring_count):
        nxt = (i + 1) % ring_count
        indices.extend((0, i + 1, nxt + 1))
    return positions, colors, indices


def _build_wave_positions(phase: float) -> list[tuple[float, float]]:
    positions: list[tuple[float, float]] = []
    width = 620.0
    half_h = 34.0
    for i in range(WAVE_SEGMENTS + 1):
        t = i / WAVE_SEGMENTS
        x = (t - 0.5) * width
        y_center = math.sin(t * math.tau * 2.0 + phase) * 28.0
        positions.append((x, y_center - half_h))
        positions.append((x, y_center + half_h))
    return positions


class Mesh2DScene(pu.SceneUnit):
    """Displays three different ``Mesh2D`` configurations."""

    def __init__(self, checker_tex: pu.Texture2D) -> None:
        super().__init__("Mesh2D", tags={"main"}, pass_name="world")
        self._checker_tex = checker_tex
        self.star_node: pu.NodeUnit | None = None
        self.quad_node: pu.NodeUnit | None = None
        self.wave_mesh: pu.Mesh2D | None = None

    def on_load(self) -> None:
        # 1) Indexed vertex-colored star
        pos, cols, idx = _build_star_mesh(points=7, outer_r=96.0, inner_r=44.0)
        self.star_node = pu.NodeUnit("StarMesh")
        self.star_node.layer = LAYER_WORLD
        self.star_node.transform.set_position(250.0, 215.0)
        self.star_node.add_component(
            pu.Mesh2D(
                positions=pos,
                colors=cols,
                indices=idx,
                primitive="triangles",
            )
        )
        self.root.attach(self.star_node)

        # 2) Textured quad mesh with UV mapping
        self.quad_node = pu.NodeUnit("TexturedQuad")
        self.quad_node.layer = LAYER_WORLD
        self.quad_node.transform.set_position(690.0, 215.0)
        self.quad_node.add_component(
            pu.Mesh2D(
                positions=[
                    (-90.0, -70.0),
                    (90.0, -70.0),
                    (90.0, 70.0),
                    (-90.0, 70.0),
                ],
                uvs=[
                    (0.0, 0.0),
                    (2.0, 0.0),
                    (2.0, 2.0),
                    (0.0, 2.0),
                ],
                colors=[
                    (255, 130, 130, 255),
                    (130, 255, 180, 255),
                    (120, 190, 255, 255),
                    (255, 235, 120, 255),
                ],
                indices=[0, 1, 2, 0, 2, 3],
                primitive="triangles",
                texture=self._checker_tex,
            )
        )
        self.root.attach(self.quad_node)

        # 3) Dynamic triangle_strip wave ribbon
        wave_cols: list[tuple[int, int, int, int]] = []
        for i in range(WAVE_SEGMENTS + 1):
            t = i / WAVE_SEGMENTS
            r = int(70 + 185 * t)
            g = int(230 - 90 * t)
            b = int(255 - 110 * (1.0 - t))
            wave_cols.append((r, g, b, 255))
            wave_cols.append((r // 2, g // 2, b, 220))

        wave_node = pu.NodeUnit("WaveRibbon")
        wave_node.layer = LAYER_WORLD
        wave_node.transform.set_position(WINDOW_W * 0.5, 425.0)
        self.wave_mesh = pu.Mesh2D(
            positions=_build_wave_positions(0.0),
            colors=wave_cols,
            primitive="triangle_strip",
        )
        wave_node.add_component(self.wave_mesh)
        self.root.attach(wave_node)

        cam = pu.Camera2D(name="MainCamera", size=(WINDOW_W, WINDOW_H), current=True)
        cam.transform.set_position(WINDOW_W * 0.5, WINDOW_H * 0.5)
        self.root.attach(cam)
        cam.reset_smoothing()


class Mesh2DApp(pu.App):
    """App showcasing ``Mesh2D`` geometry and dynamic vertex updates."""

    def on_load(self) -> None:
        setup_default_passes(self.renderer)

        img = rl.GenImageChecked(64, 64, 16, 16, rl.WHITE, (90, 110, 145, 255))
        try:
            self.checker_tex = pu.Texture2D.from_raw(rl.LoadTextureFromImage(img))
        finally:
            rl.UnloadImage(img)

        self.input = pu.Input(emit_to_bus=False)
        self.input.bind("toggle_pause", pu.KeyBinding(rl.KEY_SPACE))
        self.input.bind("quit", pu.KeyBinding(rl.KEY_ESCAPE))

        self.text = pu.Text()
        self.text.set_template("ui", "default", size=15)
        self.text["ui"]

        self._time = 0.0
        self._paused = False

        self.scene = Mesh2DScene(self.checker_tex)
        self.scene_manager.push(self.scene)

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        if self.input.is_pressed("quit"):
            self.quit()
            return
        if self.input.is_pressed("toggle_pause"):
            self._paused = not self._paused

        if not self._paused:
            self._time += dt
            if self.scene.star_node is not None:
                self.scene.star_node.transform.set_rotation(self._time * 32.0)
            if self.scene.quad_node is not None:
                self.scene.quad_node.transform.set_rotation(
                    math.sin(self._time * 1.1) * 14.0
                )
            if self.scene.wave_mesh is not None:
                self.scene.wave_mesh.update_positions(
                    _build_wave_positions(self._time * 3.0)
                )

        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((16, 18, 28, 255))
        self.scene_manager.render(self.renderer)

        state = "PAUSED" if self._paused else "RUNNING"
        self.text.render(
            f"Mesh2D Component  [{state}]  |  SPACE: Pause  |  ESC: Quit",
            pos=(20, 18),
            color=(220, 234, 252, 255),
            pass_name="ui",
            font_size=15,
            layer=LAYER_UI,
            screen_space=True,
        )
        self.text.render(
            "Indexed Triangles (vertex colors)",
            pos=(115, 326),
            color=(255, 210, 130, 220),
            pass_name="ui",
            font_size=15,
            layer=LAYER_UI,
            screen_space=True,
        )
        self.text.render(
            "Textured Quad (UV tiling 2x2)",
            pos=(575, 326),
            color=(165, 225, 255, 220),
            pass_name="ui",
            font_size=15,
            layer=LAYER_UI,
            screen_space=True,
        )
        self.text.render(
            "Dynamic triangle_strip (update_positions)",
            pos=(320, 495),
            color=(165, 240, 210, 220),
            pass_name="ui",
            font_size=15,
            layer=LAYER_UI,
            screen_space=True,
        )

        self.renderer.flush_all()
        self.window.end_drawing()

    def on_unload(self) -> None:
        rl.UnloadTexture(self.checker_tex.raw_texture)


def main() -> None:
    app = pu.init(
        Mesh2DApp(),
        default_app_config(
            title="Mesh2D Component Example",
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
