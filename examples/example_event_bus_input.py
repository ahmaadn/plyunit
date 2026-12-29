"""Example: EventBus input path (action.* / mouse.*) vs direct Input polling.

Controls:
- WASD / arrows: move (poll path still works)
- Space: jump via bus event action.jump.pressed
- Ctrl+R: reset player position & clear log via action.reset.pressed
- Ctrl+Alt+A: combo demo via action.combo_alert.pressed (does not trigger move_left)
- Left click: bus event mouse.left.pressed
"""

from __future__ import annotations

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
        self.mouse = pu.Mouse(emit_to_bus=True)

        self.input.load_dict({
            "actions": {
                "move_up": [
                    {"type": "key", "key": pu.KeyBinding.KEY_W.key},
                    {"type": "key", "key": pu.KeyBinding.KEY_UP.key},
                ],
                "move_down": [
                    {"type": "key", "key": pu.KeyBinding.KEY_S.key},
                    {"type": "key", "key": pu.KeyBinding.KEY_DOWN.key},
                ],
                "move_left": [
                    {"type": "key", "key": pu.KeyBinding.KEY_A.key},
                    {"type": "key", "key": pu.KeyBinding.KEY_LEFT.key},
                ],
                "move_right": [
                    {"type": "key", "key": pu.KeyBinding.KEY_D.key},
                    {"type": "key", "key": pu.KeyBinding.KEY_RIGHT.key},
                ],
                "jump": [
                    {"type": "key", "key": pu.KeyBinding.KEY_SPACE.key},
                ],
                "reset": [
                    {
                        "type": "key",
                        "key": pu.KeyBinding.KEY_R.key,
                        "ctrl": True,
                    },
                ],
                "combo_alert": [
                    {
                        "type": "key",
                        "key": pu.KeyBinding.KEY_A.key,
                        "ctrl": True,
                        "alt": True,
                    },
                ],
            },
        })

        self._log: list[str] = []
        self._pos = [200.0, 200.0]

        self.event_bus.subscribe(
            "action.jump.pressed",
            self._on_jump,
            priority=10,
        )
        self.event_bus.subscribe(
            "action.reset.pressed",
            self._on_reset,
            priority=10,
        )
        self.event_bus.subscribe(
            "action.combo_alert.pressed",
            self._on_combo_alert,
            priority=10,
        )
        self.event_bus.subscribe(
            "mouse.left.pressed",
            self._on_click,
            priority=0,
        )
        self.on_begin_update.connect(self._poll_input)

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

    def _poll_input(self, dt: float) -> None:
        self.input.update(dt)
        self.mouse.update(dt)

    def _on_jump(self, **kwargs) -> None:
        self._append_log(f"bus jump action={kwargs.get('action')}")

    def _on_reset(self, **kwargs) -> None:
        self._pos = [200.0, 200.0]
        self._log.clear()
        self._append_log(f"bus ctrl+r reset action={kwargs.get('action')}")

    def _on_combo_alert(self, **kwargs) -> None:
        self._append_log(f"bus ctrl+alt+a action={kwargs.get('action')}")

    def _on_click(self, **kwargs) -> None:
        pos = kwargs.get("position", (0.0, 0.0))
        self._append_log(f"bus click pos={pos}")

    def _append_log(self, line: str) -> None:
        self._log.append(line)
        if len(self._log) > 8:
            self._log.pop(0)

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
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
            "Space=jump  Click=mouse  WASD=move  Ctrl+R=reset  Ctrl+Alt+A=combo",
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
