"""Interactive showcase for the ``NinePatchRenderer`` component.

Demonstrates ``nine_patch``, ``three_patch_horizontal``, and
``three_patch_vertical`` layouts with procedurally generated textures.

Controls:
    WASD / Arrow   Resize the interactive 9-patch panel
    SPACE          Toggle auto-pulse animation
    R              Reset panel size
    ESC            Quit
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
from plyunit.core.types import NPatchInfo

WINDOW_W = 960
WINDOW_H = 540


def _make_panel_texture(
    size: int,
    border: int,
    bg: tuple[int, int, int, int],
    edge: tuple[int, int, int, int],
    corner: tuple[int, int, int, int],
) -> pu.Texture2D:
    """Generate a crisp bordered panel texture for 9-slice / 3-slice demos."""
    img_ptr = rl.ffi.new("struct Image *", rl.GenImageColor(size, size, bg))
    try:
        # Outer frame
        rl.ImageDrawRectangleLines(img_ptr, 0, 0, size, size, edge)
        rl.ImageDrawRectangleLines(img_ptr, 1, 1, size - 2, size - 2, edge)
        # Inner bevel line
        rl.ImageDrawRectangleLines(
            img_ptr,
            border - 2,
            border - 2,
            size - (border - 2) * 2,
            size - (border - 2) * 2,
            (edge[0], edge[1], edge[2], 140),
        )
        # Corner rivets so fixed corners are visually obvious when stretched
        for cx in (3, size - 7):
            for cy in (3, size - 7):
                rl.ImageDrawRectangle(img_ptr, cx, cy, 4, 4, corner)
        return pu.Texture2D.from_raw(rl.LoadTextureFromImage(img_ptr[0]))
    finally:
        rl.UnloadImage(img_ptr[0])


class NinePatchScene(pu.SceneUnit):
    """Displays three NinePatchRenderer layouts side by side."""

    def __init__(self, app: NinePatchApp) -> None:
        super().__init__("NinePatch", tags={"main"}, pass_name="world")
        self._app = app
        self.panel_node: pu.NodeUnit | None = None
        self.panel_patch: pu.NinePatchRenderer | None = None
        self.bar_h_patch: pu.NinePatchRenderer | None = None
        self.bar_v_patch: pu.NinePatchRenderer | None = None

    def on_load(self) -> None:
        panel_tex = self._app.panel_tex
        bar_tex = self._app.bar_tex

        # 1) Interactive 9-slice panel centered left
        self.panel_node = pu.NodeUnit("ResizablePanel")
        self.panel_node.layer = LAYER_WORLD
        self.panel_node.transform.set_position(320.0, 290.0)
        self.panel_patch = pu.NinePatchRenderer(
            size=(260.0, 170.0),
            pivot=(130.0, 85.0),
            npatch_info=NPatchInfo(
                source=(0.0, 0.0, 48.0, 48.0),
                left=14,
                top=14,
                right=14,
                bottom=14,
                layout="nine_patch",
            ),
            texture=panel_tex,
            tint=(255, 255, 255, 255),
        )
        self.panel_node.add_component(self.panel_patch)
        self.root.attach(self.panel_node)

        # 2) Horizontal 3-slice progress/header bar
        bar_h_node = pu.NodeUnit("ThreePatchH")
        bar_h_node.layer = LAYER_WORLD
        bar_h_node.transform.set_position(720.0, 185.0)
        self.bar_h_patch = pu.NinePatchRenderer(
            size=(280.0, 48.0),
            pivot=(140.0, 24.0),
            npatch_info=NPatchInfo(
                source=(0.0, 0.0, 48.0, 48.0),
                left=14,
                top=0,
                right=14,
                bottom=0,
                layout="three_patch_horizontal",
            ),
            texture=bar_tex,
        )
        bar_h_node.add_component(self.bar_h_patch)
        self.root.attach(bar_h_node)

        # 3) Vertical 3-slice pillar
        bar_v_node = pu.NodeUnit("ThreePatchV")
        bar_v_node.layer = LAYER_WORLD
        bar_v_node.transform.set_position(720.0, 365.0)
        self.bar_v_patch = pu.NinePatchRenderer(
            size=(48.0, 210.0),
            pivot=(24.0, 105.0),
            npatch_info=NPatchInfo(
                source=(0.0, 0.0, 48.0, 48.0),
                left=0,
                top=14,
                right=0,
                bottom=14,
                layout="three_patch_vertical",
            ),
            texture=bar_tex,
            tint=(150, 235, 255, 255),
        )
        bar_v_node.add_component(self.bar_v_patch)
        self.root.attach(bar_v_node)

        cam = pu.Camera2D(name="MainCamera", size=(WINDOW_W, WINDOW_H), current=True)
        cam.transform.set_position(WINDOW_W * 0.5, WINDOW_H * 0.5)
        self.root.attach(cam)
        cam.reset_smoothing()


class NinePatchApp(pu.App):
    """App showcasing ``NinePatchRenderer`` with built-in services."""

    def __init__(self) -> None:
        super().__init__()
        self.panel_tex: pu.Texture2D | None = None
        self.bar_tex: pu.Texture2D | None = None

    def on_load(self) -> None:
        setup_default_passes(self.renderer)

        self.panel_tex = _make_panel_texture(
            size=48,
            border=14,
            bg=(34, 46, 72, 255),
            edge=(110, 190, 255, 255),
            corner=(255, 220, 110, 255),
        )
        self.bar_tex = _make_panel_texture(
            size=48,
            border=14,
            bg=(46, 72, 66, 255),
            edge=(110, 240, 180, 255),
            corner=(255, 160, 110, 255),
        )

        self.input = pu.Input(emit_to_bus=False)
        self.input.bind_axis(
            "resize_x",
            negative=(pu.KeyBinding(rl.KEY_A), pu.KeyBinding(rl.KEY_LEFT)),
            positive=(pu.KeyBinding(rl.KEY_D), pu.KeyBinding(rl.KEY_RIGHT)),
        )
        self.input.bind_axis(
            "resize_y",
            negative=(pu.KeyBinding(rl.KEY_W), pu.KeyBinding(rl.KEY_UP)),
            positive=(pu.KeyBinding(rl.KEY_S), pu.KeyBinding(rl.KEY_DOWN)),
        )
        self.input.bind("toggle_pulse", pu.KeyBinding(rl.KEY_SPACE))
        self.input.bind("reset", pu.KeyBinding(rl.KEY_R))
        self.input.bind("quit", pu.KeyBinding(rl.KEY_ESCAPE))

        self.text = pu.Text()
        self.text.set_template("ui", "default", size=15)
        self.text["ui"]

        self._time = 0.0
        self._pulse = True
        self._panel_size = (260.0, 170.0)

        self.scene = NinePatchScene(self)
        self.scene_manager.push(self.scene)

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        if self.input.is_pressed("quit"):
            self.quit()
            return
        if self.input.is_pressed("toggle_pulse"):
            self._pulse = not self._pulse
        if self.input.is_pressed("reset"):
            self._panel_size = (260.0, 170.0)
            self._pulse = True

        dx = self.input.get_axis("resize_x")
        dy = self.input.get_axis("resize_y")
        if dx != 0.0 or dy != 0.0:
            self._pulse = False
            w = max(48.0, min(480.0, self._panel_size[0] + dx * 180.0 * dt))
            h = max(48.0, min(320.0, self._panel_size[1] + dy * 180.0 * dt))
            self._panel_size = (w, h)

        self._time += dt
        patch = self.scene.panel_patch
        if patch is not None:
            if self._pulse:
                w = 240.0 + math.sin(self._time * 1.8) * 110.0
                h = 160.0 + math.cos(self._time * 1.3) * 65.0
                self._panel_size = (w, h)
            patch.set_size(self._panel_size[0], self._panel_size[1])
            patch.pivot = (self._panel_size[0] * 0.5, self._panel_size[1] * 0.5)

        if self.scene.bar_h_patch is not None:
            bw = 230.0 + math.sin(self._time * 2.1) * 90.0
            self.scene.bar_h_patch.set_size(bw, 48.0)
            self.scene.bar_h_patch.pivot = (bw * 0.5, 24.0)

        if self.scene.bar_v_patch is not None:
            bh = 170.0 + math.cos(self._time * 1.6) * 70.0
            self.scene.bar_v_patch.set_size(48.0, bh)
            self.scene.bar_v_patch.pivot = (24.0, bh * 0.5)

        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((16, 20, 30, 255))
        self.scene_manager.render(self.renderer)

        pw, ph = self._panel_size
        mode = "PULSE" if self._pulse else "MANUAL"
        self.text.render(
            f"NinePatchRenderer  [{mode}]  Panel: {pw:.0f}x{ph:.0f}\n"
            "WASD/Arrows: Resize  |  SPACE: Toggle Pulse  |  R: Reset  |  ESC: Quit",
            pos=(20, 18),
            color=(215, 230, 250, 255),
            pass_name="ui",
            font_size=15,
            layer=LAYER_UI,
            screen_space=True,
        )
        self.text.render(
            "nine_patch",
            pos=(272, 470),
            color=(175, 205, 240, 220),
            pass_name="ui",
            font_size=15,
            layer=LAYER_UI,
            screen_space=True,
        )
        self.text.render(
            "three_patch_horizontal",
            pos=(628, 128),
            color=(150, 235, 195, 220),
            pass_name="ui",
            font_size=15,
            layer=LAYER_UI,
            screen_space=True,
        )
        self.text.render(
            "three_patch_vertical",
            pos=(640, 490),
            color=(150, 225, 255, 220),
            pass_name="ui",
            font_size=15,
            layer=LAYER_UI,
            screen_space=True,
        )

        self.renderer.flush_all()
        self.window.end_drawing()

    def on_unload(self) -> None:
        if self.panel_tex is not None:
            rl.UnloadTexture(self.panel_tex.raw_texture)
            self.panel_tex = None
        if self.bar_tex is not None:
            rl.UnloadTexture(self.bar_tex.raw_texture)
            self.bar_tex = None


def main() -> None:
    app = pu.init(
        NinePatchApp(),
        default_app_config(
            title="NinePatchRenderer Example",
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
