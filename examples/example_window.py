"""Interactive Window API showcase.

Demonstrates display modes (windowed / borderless / fullscreen), ScaleMode
(LETTERBOX / INTEGER / STRETCH / EXPAND), preset resolutions and monitor
detection, VSync & texture-filter toggles, virtual mouse mapping, and deferred
screenshots using ``with self.window.virtual_frame():``.

Controls:
    WASD / Arrows : Move player
    1 .. 4        : LETTERBOX / INTEGER / STRETCH / EXPAND
    5 .. 8        : 1280x720 / 1600x900 / 1920x1080 / Monitor size
    F / B         : Toggle Fullscreen / Borderless
    V             : Toggle VSync
    T             : Cycle TextureFilterMode (AUTO / POINT / BILINEAR)
    P             : Take deferred screenshot
"""

from __future__ import annotations

import math
from datetime import datetime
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

WORLD_SIZE = 2000
GRID_STEP = 100
PLAYER_SIZE = 32
PLAYER_SPEED = 280.0

WINDOW_PRESETS: tuple[tuple[int, int], ...] = (
    (1280, 720),
    (1600, 900),
    (1920, 1080),
)

FILTER_CYCLE: tuple[tuple[str, int | None], ...] = (
    ("auto", None),
    ("point", rl.TEXTURE_FILTER_POINT),
    ("bilinear", rl.TEXTURE_FILTER_BILINEAR),
)


def supported_resolutions(
    window: pu.Window, candidates: tuple[tuple[int, int], ...]
) -> list[tuple[int, int]]:
    mon_w, mon_h = window.get_monitor_size()
    return [(w, h) for w, h in candidates if w <= mon_w and h <= mon_h]


class WorldGrid(pu.NodeUnit):
    """Draw a reference grid and world border."""

    def __init__(self) -> None:
        super().__init__(name="WorldGrid")
        self.layer = LAYER_BACKGROUND

    def get_render_bounds(self) -> tuple[float, float, float, float]:
        return (0.0, 0.0, float(WORLD_SIZE), float(WORLD_SIZE))

    def draw(self, canvas: pu.Canvas2D) -> None:
        for i in range(0, WORLD_SIZE + 1, GRID_STEP):
            canvas.draw_line(
                start=(i, 0),
                end=(i, WORLD_SIZE),
                color=(48, 56, 72, 255),
            )
            canvas.draw_line(
                start=(0, i),
                end=(WORLD_SIZE, i),
                color=(48, 56, 72, 255),
            )
        canvas.draw_rectangle(
            rect=(0, 0, WORLD_SIZE, WORLD_SIZE),
            color=(220, 75, 75, 255),
            outline_only=True,
            thickness=3.0,
        )


class Player(pu.NodeUnit):
    """Player square controlled via WASD / arrow keys."""

    def __init__(self) -> None:
        super().__init__(name="Player")
        self.layer = LAYER_WORLD + 100

    def update(self, dt: float) -> None:
        kb = self.one("@Input", scope="global")
        dx = kb.get_axis("move_left", "move_right")
        dy = kb.get_axis("move_up", "move_down")
        if dx == 0.0 and dy == 0.0:
            return
        length = math.hypot(dx, dy)
        nx = dx / length
        ny = dy / length
        cx, cy = self.transform.local.position
        px = max(0.0, min(WORLD_SIZE - PLAYER_SIZE, cx + nx * PLAYER_SPEED * dt))
        py = max(0.0, min(WORLD_SIZE - PLAYER_SIZE, cy + ny * PLAYER_SPEED * dt))
        self.transform.set_position(px, py)

    def draw(self, canvas: pu.Canvas2D) -> None:
        x, y = self.world_transform_lerp().position
        canvas.draw_rectangle(
            rect=(x, y, PLAYER_SIZE, PLAYER_SIZE),
            color=(80, 165, 255, 255),
            roundness=0.2,
            segments=4,
        )
        canvas.draw_rectangle(
            rect=(x, y, PLAYER_SIZE, PLAYER_SIZE),
            color=(220, 240, 255, 255),
            outline_only=True,
            thickness=2.0,
        )


class MainScene(pu.SceneUnit):
    """Scene holding the world grid and controllable player."""

    def __init__(self) -> None:
        super().__init__(name="Main", tags={"main"}, pass_name="world")

    def on_load(self) -> None:
        self.root.attach(WorldGrid())
        player = Player()
        self.root.attach(player)
        player.transform.set_position(WORLD_SIZE * 0.5, WORLD_SIZE * 0.5)
        self.camera = pu.Camera2D(
            name="MainCamera",
            size=(640, 360),
            current=True,
            position_smoothing_speed=8.0,
        )
        player.attach(self.camera)
        self.camera.reset_smoothing()


class WindowExampleApp(pu.App):
    """Showcase application for the Window, ScaleMode, VSync, and graphics APIs."""

    def on_load(self) -> None:
        setup_default_passes(self.renderer)
        self.input = pu.Input()
        self.mouse = pu.Mouse()
        self.text = pu.Text()
        self.text.set_template("hud", "default", size=14)
        self.text["hud"]

        self.input.bind("move_up", pu.KeyBinding.KEY_W, pu.KeyBinding.KEY_UP)
        self.input.bind("move_down", pu.KeyBinding.KEY_S, pu.KeyBinding.KEY_DOWN)
        self.input.bind("move_left", pu.KeyBinding.KEY_A, pu.KeyBinding.KEY_LEFT)
        self.input.bind("move_right", pu.KeyBinding.KEY_D, pu.KeyBinding.KEY_RIGHT)

        self.input.bind("scale_letterbox", pu.KeyBinding.KEY_ONE)
        self.input.bind("scale_integer", pu.KeyBinding.KEY_TWO)
        self.input.bind("scale_stretch", pu.KeyBinding.KEY_THREE)
        self.input.bind("scale_expand", pu.KeyBinding.KEY_FOUR)

        self.input.bind("res_720", pu.KeyBinding.KEY_FIVE)
        self.input.bind("res_900", pu.KeyBinding.KEY_SIX)
        self.input.bind("res_1080", pu.KeyBinding.KEY_SEVEN)
        self.input.bind("res_monitor", pu.KeyBinding.KEY_EIGHT)

        self.input.bind("toggle_fullscreen", pu.KeyBinding.KEY_F)
        self.input.bind("toggle_borderless", pu.KeyBinding.KEY_B)
        self.input.bind("toggle_vsync", pu.KeyBinding.KEY_V)
        self.input.bind("cycle_filter", pu.KeyBinding.KEY_T)
        self.input.bind("screenshot", pu.KeyBinding.KEY_P)

        self.scene_manager.push(MainScene())
        self._filter_idx = 0
        self._last_shot = "none"

    def _handle_hotkeys(self) -> None:
        scale_map = (
            ("scale_letterbox", pu.ScaleMode.LETTERBOX),
            ("scale_integer", pu.ScaleMode.INTEGER),
            ("scale_stretch", pu.ScaleMode.STRETCH),
            ("scale_expand", pu.ScaleMode.EXPAND),
        )
        for action, mode in scale_map:
            if self.input.is_pressed(action):
                self.window.set_scale_mode(mode)

        res_map = (
            ("res_720", WINDOW_PRESETS[0]),
            ("res_900", WINDOW_PRESETS[1]),
            ("res_1080", WINDOW_PRESETS[2]),
        )
        for action, (w, h) in res_map:
            if self.input.is_pressed(action):
                self.window.set_window_size(w, h)
        if self.input.is_pressed("res_monitor"):
            mon_w, mon_h = self.window.get_monitor_size()
            self.window.set_window_size(mon_w, mon_h)

        if self.input.is_pressed("toggle_fullscreen"):
            self.window.set_display_mode(
                pu.DisplayMode.WINDOWED
                if self.window.display_mode is pu.DisplayMode.FULLSCREEN
                else pu.DisplayMode.FULLSCREEN
            )
        if self.input.is_pressed("toggle_borderless"):
            self.window.set_display_mode(
                pu.DisplayMode.WINDOWED
                if self.window.display_mode is pu.DisplayMode.BORDERLESS
                else pu.DisplayMode.BORDERLESS
            )
        if self.input.is_pressed("toggle_vsync"):
            self.window.set_vsync(not self.window.is_vsync())
        if self.input.is_pressed("cycle_filter"):
            self._filter_idx = (self._filter_idx + 1) % len(FILTER_CYCLE)
            _, mode = FILTER_CYCLE[self._filter_idx]
            self.window.set_texture_filter(mode)
        if self.input.is_pressed("screenshot"):
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            self._last_shot = str(
                self.window.screenshot(Path("screenshots") / f"shot_{stamp}.png")
            )

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        self._handle_hotkeys()
        scene = self.scene_manager.current
        if scene is not None and scene.active_camera is not None:
            scene.active_camera.update(self.window.unscaled_dt)
        self.renderer.reset_frame()

        self.renderer.reset_frame()
        self.window.clear_background((22, 26, 36, 255))
        self.scene_manager.render(self.renderer)
        self._render_hud()
        self.renderer.flush_all()

    def _render_hud(self) -> None:
        win_w, win_h = self.window.window_size
        virt_w, virt_h = self.window.virtual_size
        mon_w, mon_h = self.window.get_monitor_size()
        mon_hz = self.window.get_monitor_refresh_rate()
        vp = self.window.viewport
        mx, my = self.mouse.position
        supported = ", ".join(
            f"{w}x{h}" for w, h in supported_resolutions(self.window, WINDOW_PRESETS)
        )
        filter_label = FILTER_CYCLE[self._filter_idx][0]
        lines = [
            f"Window  : {win_w}x{win_h} ({self.window.display_mode.value})",
            f"Virtual : {virt_w}x{virt_h} ({self.window.scale_mode.value})",
            f"Scale   : {vp.scale_x:.2f}x{vp.scale_y:.2f} @ ({vp.x:.0f}, {vp.y:.0f})",
            f"Monitor : {mon_w}x{mon_h} @ {mon_hz}Hz | Presets: {supported}",
            (
                f"Graphics: VSync={'ON' if self.window.is_vsync() else 'OFF'} | "
                f"FPS={self.window.get_fps()} | "
                f"Filter={filter_label} | "
                f"MSAA4x={'ON' if self.window.msaa_4x else 'OFF'}"
            ),
            f"Mouse   : ({mx:.1f}, {my:.1f}) | Shot: {self._last_shot}",
            (
                "1-4 Scale | 5-8 Size/Monitor | "
                "F Fullscreen | B Borderless | V VSync | T Filter | P Shot"
            ),
        ]
        for idx, line in enumerate(lines):
            self.text.render(
                line,
                pos=(10, 10 + idx * 18),
                color=(225, 232, 242, 255),
                pass_name="ui",
                layer=LAYER_UI,
                screen_space=True,
            )

        self.renderer.render_custom(
            pass_name="ui",
            layer=LAYER_UI,
            z=10,
            screen_space=True,
            draw_func=lambda canvas, x=mx, y=my: canvas.draw_circle(
                center=(x, y),
                radius=4.0,
                color=(255, 220, 80, 220),
            ),
        )


def main() -> None:
    app = pu.init(
        WindowExampleApp(),
        default_app_config(
            title="plyunit Window API Example",
            window_width=1280,
            window_height=720,
            target_fps=120,
            graphics=default_graphics_config(
                virtual_size=(640, 360),
                scale_mode=pu.ScaleMode.LETTERBOX,
                vsync=True,
                msaa_4x=True,
            ),
        ),
    )
    app.run()


if __name__ == "__main__":
    main()
