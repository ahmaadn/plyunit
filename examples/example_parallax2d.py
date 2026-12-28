"""Interactive showcase for the ``Parallax2D`` node using real image assets.

Demonstrates multi-layer camera-relative scroll scaling, ``autoscroll``, and
horizontal tiling (``repeat_size`` + ``repeat_times``) with sprites loaded from
``examples/data`` via ``Assets`` and ``SpriteRenderer``.

Controls:
    WASD / Arrow   Pan camera horizontally / vertically
    SPACE          Toggle auto-pan camera
    R              Reset camera
    ESC            Quit
"""

from __future__ import annotations

import math
from pathlib import Path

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

DATA_DIR = Path(__file__).parent / "data"
VIRTUAL_W = 768
VIRTUAL_H = 416
WINDOW_W = 1152
WINDOW_H = 624

SKY_W = 768.0
SKY_H = 416.0
GRASS_W = 352.0
GRASS_H = 416.0
STATUE_W = 112.0
STATUE_H = 224.0


def _make_sprite_layer(
    *,
    name: str,
    asset_key: str,
    pivot: tuple[float, float],
    layer: int,
    scroll_scale: tuple[float, float],
    repeat_size: tuple[float, float],
    repeat_times: int,
    scroll_offset: tuple[float, float] = (0.0, 0.0),
    autoscroll: tuple[float, float] = (0.0, 0.0),
    position: tuple[float, float] = (0.0, 0.0),
    scale: float = 1.0,
    tint: tuple[int, int, int, int] = (255, 255, 255, 255),
) -> pu.Parallax2D:
    parallax = pu.Parallax2D(
        name=name,
        scroll_scale=scroll_scale,
        scroll_offset=scroll_offset,
        autoscroll=autoscroll,
        repeat_size=repeat_size,
        repeat_times=repeat_times,
    )
    sprite_node = pu.NodeUnit(name=f"{name}Sprite")
    sprite_node.layer = layer
    sprite_node.transform.set_position(position[0], position[1])
    sprite_node.add_component(
        pu.SpriteRenderer(
            asset_key=asset_key,
            pivot=pivot,
            scale=scale,
            tint=tint,
            layer=layer,
        )
    )
    parallax.attach(sprite_node)
    return parallax


class ParallaxScene(pu.SceneUnit):
    """Layers sky, far grass, near grass, and repeating foreground statues."""

    def __init__(self) -> None:
        super().__init__("ParallaxDemo", tags={"main"}, pass_name="world")
        self.camera: pu.Camera2D | None = None

    def on_load(self) -> None:
        # Distant night sky & moon (slow parallax + gentle cloud drift)
        self.root.attach(
            _make_sprite_layer(
                name="SkyBackground",
                asset_key="bg_sky",
                pivot=(SKY_W * 0.5, SKY_H * 0.5),
                layer=LAYER_BACKGROUND,
                scroll_scale=(0.12, 0.06),
                autoscroll=(8.0, 0.0),
                repeat_size=(SKY_W, 0.0),
                repeat_times=3,
            )
        )

        # Far graveyard silhouette (dimmed cool tint, shifted horizontally)
        self.root.attach(
            _make_sprite_layer(
                name="FarGrass",
                asset_key="bg_grass",
                pivot=(GRASS_W * 0.5, GRASS_H * 0.5),
                layer=LAYER_BACKGROUND + 20,
                scroll_scale=(0.35, 0.14),
                scroll_offset=(GRASS_W * 0.5, 0.0),
                repeat_size=(GRASS_W, 0.0),
                repeat_times=5,
                position=(0.0, -18.0),
                tint=(140, 155, 190, 235),
            )
        )

        # Near graveyard grass & tombstones
        self.root.attach(
            _make_sprite_layer(
                name="NearGrass",
                asset_key="bg_grass",
                pivot=(GRASS_W * 0.5, GRASS_H * 0.5),
                layer=LAYER_BACKGROUND + 40,
                scroll_scale=(0.65, 0.24),
                repeat_size=(GRASS_W, 0.0),
                repeat_times=5,
                position=(0.0, 12.0),
            )
        )

        # World-space foreground statues (1:1 camera movement, infinitely tiled)
        self.root.attach(
            _make_sprite_layer(
                name="ForegroundStatues",
                asset_key="fg_statue",
                pivot=(STATUE_W * 0.5, STATUE_H),
                layer=LAYER_WORLD,
                scroll_scale=(1.0, 1.0),
                repeat_size=(420.0, 0.0),
                repeat_times=5,
                position=(0.0, 188.0),
                scale=0.65,
            )
        )

        self.camera = pu.Camera2D(
            name="MainCamera",
            size=(VIRTUAL_W, VIRTUAL_H),
            current=True,
            position_smoothing_speed=8.0,
        )
        self.camera.transform.set_position(0.0, 0.0)
        self.root.attach(self.camera)
        self.camera.reset_smoothing()


class ParallaxApp(pu.App):
    """App showcasing ``Parallax2D`` depth layers with real sprite assets."""

    def on_load(self) -> None:
        setup_default_passes(self.renderer)

        assets: pu.Assets = self.one("@Assets")
        assets.load_asset("Background_0.png", asset_id="bg_sky")
        assets.load_asset("Grass_background_1.png", asset_id="bg_grass")
        assets.load_asset("Salt.png", asset_id="fg_statue")
        for key in ("bg_sky", "bg_grass", "fg_statue"):
            pu.Canvas2D.set_texture_filter(
                assets.get_asset(key), rl.TEXTURE_FILTER_POINT
            )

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
        self.text.set_template("ui", "default", size=14)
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
            self._time = 0.0
            self.scene.camera.transform.set_position(0.0, 0.0)
            self.scene.camera.reset_smoothing()

        dx = self.input.get_axis("cam_x")
        dy = self.input.get_axis("cam_y")
        if self.scene.camera is not None:
            if dx != 0.0 or dy != 0.0:
                self._auto = False
                cx, cy = self.scene.camera.transform.local.position
                self.scene.camera.transform.set_position(
                    cx + dx * 220.0 * dt,
                    max(-36.0, min(24.0, cy + dy * 120.0 * dt)),
                )
            elif self._auto:
                self._time += dt
                self.scene.camera.transform.set_position(
                    self._time * 100.0,
                    math.sin(self._time * 0.7) * 16.0,
                )

        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        if self.scene.camera is not None:
            self.scene.camera.update(self.window.unscaled_dt)

        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((14, 19, 39, 255))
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
            pos=(16, 14),
            color=(220, 236, 255, 255),
            pass_name="ui",
            font_size=14,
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
            assets_path=DATA_DIR,
            target_fps=60,
            graphics=default_graphics_config(
                virtual_size=(VIRTUAL_W, VIRTUAL_H),
                scale_mode=pu.ScaleMode.LETTERBOX,
                stretch_mode=pu.StretchMode.CANVAS_ITEMS,
                texture_filter="point",
                vsync=True,
                msaa_4x=True,
                map_mouse=True,
            ),
        ),
        animations=None,
    )
    app.run()


if __name__ == "__main__":
    main()
