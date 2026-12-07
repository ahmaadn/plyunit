"""Example: optional ImGui UI (immediate-mode only).

Requires the **imgui** extra: ``uv sync --package plyunit --extra imgui`` in the
monorepo workspace.

Controls:
- ImGui demo window (built-in)
- Custom panel with FPS + counter
"""

from __future__ import annotations

from imgui_bundle import imgui

import plyunit as pu
from examples._helpers import LAYER_WORLD, default_app_config, setup_default_passes


class ImGuiApp(pu.App):
    def on_load(self) -> None:
        setup_default_passes(self.renderer)
        self._counter = 0
        self.assets.store_texture(
            "imgui_world_rect",
            self.canvas.create_texture(
                160,
                100,
                lambda c: c.draw_rectangle(
                    rect=(0, 0, 160, 100), color=(70, 110, 180, 255)
                ),
            ),
        )
        self._world_texture = self.assets.get_asset("imgui_world_rect")
        imgui_service = self.one("@ImGui", scope="global")
        imgui_service.add_draw(self._draw_ui)

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((20, 22, 30, 255))
        self.scene_manager.render(self.renderer)

        # Queued world content (ImGui is separate, immediate, post-pass).
        self.renderer.render_sprite(
            pass_name="world",
            z=0,
            layer=LAYER_WORLD,
            texture=self._world_texture,
            pos=(80, 80),
        )

        self.renderer.flush_all()

        # ImGui draws on top of the game, still inside the drawing block.
        imgui_service = self.one_or_none("@ImGui", scope="global")
        if imgui_service is not None:
            imgui_service.frame(dt)

        self.window.end_drawing()

    def _draw_ui(self) -> None:
        imgui.begin("Plyunit ImGui")
        imgui.text("Immediate-mode UI (no scene traversal)")
        imgui.text(f"FPS: {imgui.get_io().framerate:.1f}")
        if imgui.button("Increment"):
            self._counter += 1
        imgui.same_line()
        imgui.text(f"count = {self._counter}")
        imgui.end()
        imgui.show_demo_window()


def main() -> None:
    app = pu.init(
        ImGuiApp(),
        default_app_config(
            title="ImGui Example",
            window_width=960,
            window_height=600,
            imgui=pu.ImGuiConfig(enabled=True, dark_style=True, no_ini=True),
        ),
    )
    app.run()


if __name__ == "__main__":
    main()
