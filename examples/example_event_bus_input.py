"""Example: EventBus input path (key.* / mouse.*) vs direct Input polling.

Controls:
- WASD / arrows: move (poll path still works)
- Space: jump via bus event key.jump.pressed
- Left click: bus event mouse.left.pressed
"""

from __future__ import annotations

import raylib as rl

import plyunit as pu
from examples._helpers import (
    LAYER_UI,
    LAYER_WORLD,
    default_app_config,
    setup_default_passes,
)


class EventBusInputApp(pu.App):
    def on_load(self) -> None:
        setup_default_passes(self.renderer)
        pu.EventBus()
        self.event_bus = self.one("@EventBus")

        self.input = pu.Input(emit_to_bus=True)
        self.mouse = pu.Mouse()

        self.input.map("move_up", rl.KEY_W, rl.KEY_UP)
        self.input.map("move_down", rl.KEY_S, rl.KEY_DOWN)
        self.input.map("move_left", rl.KEY_A, rl.KEY_LEFT)
        self.input.map("move_right", rl.KEY_D, rl.KEY_RIGHT)
        self.input.map("jump", rl.KEY_SPACE)

        self._log: list[str] = []
        self._pos = [200.0, 200.0]

        self.event_bus.subscribe(
            "key.jump.pressed",
            self._on_jump,
            priority=10,
        )
        self.event_bus.subscribe(
            "mouse.left.pressed",
            self._on_click,
            priority=0,
        )

        self.text = pu.Text()
        self.text.set_template("header", "default", size=16)
        self.text.set_template("log", "default", size=14)
        self.assets.store_texture(
            "event_bus_player",
            self.canvas.create_texture(
                28,
                28,
                lambda c: c.draw_rectangle(
                    rect=(0, 0, 28, 28), color=(80, 200, 120, 255)
                ),
            ),
        )
        self._player_texture = self.assets.get_asset("event_bus_player")

    def _on_jump(self, **kwargs) -> None:
        self._log.append(f"bus jump action={kwargs.get('action')}")
        if len(self._log) > 8:
            self._log.pop(0)

    def _on_click(self, **kwargs) -> None:
        pos = kwargs.get("position", (0.0, 0.0))
        self._log.append(f"bus click pos={pos}")
        if len(self._log) > 8:
            self._log.pop(0)

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        self.input.update(dt)
        self.mouse.update(dt)
        dx = self.input.get_axis("move_left", "move_right")
        dy = self.input.get_axis("move_up", "move_down")
        self._pos[0] += dx * 180.0 * dt
        self._pos[1] += dy * 180.0 * dt
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((14, 16, 28, 255))
        self.scene_manager.render(self.renderer)

        x, y = self._pos
        self.renderer.render_sprite(
            pass_name="world",
            z=0,
            layer=LAYER_WORLD,
            texture=self._player_texture,
            pos=(x, y),
        )
        self.text["header"].render(
            "EventBus input: Space=jump, click=mouse, WASD=poll move",
            pos=(12, 12),
            color=(230, 235, 255, 255),
            pass_name="ui",
            z=0,
            layer=LAYER_UI,
            screen_space=True,
        )
        for i, line in enumerate(self._log):
            self.text["log"].render(
                line,
                pos=(12, 40 + i * 18),
                color=(160, 170, 200, 255),
                pass_name="ui",
                z=0,
                layer=LAYER_UI,
                screen_space=True,
            )

        self.renderer.flush_all()
        self.window.end_drawing()


def main() -> None:
    app = pu.init(
        EventBusInputApp(),
        default_app_config(
            title="EventBus Input Example",
            window_width=640,
            window_height=400,
        ),
    )
    app.run()


if __name__ == "__main__":
    main()
