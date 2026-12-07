"""Example: stencil buffer masking (circle clip + inverse hole).

Controls:
- Space: toggle inverse mask
"""

from __future__ import annotations

import time

import raylib as rl

import plyunit as pu
from examples._helpers import default_app_config


class StencilApp(pu.App):
    def on_load(self) -> None:
        self.input = pu.Input()
        self.input.map("toggle_inverse", rl.KEY_SPACE)
        self._t0 = time.perf_counter()
        self._inverse = False
        # Ensure GL stencil entry points are loaded after the window exists.
        self.canvas.init_stencil()

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        if self.input.is_pressed("toggle_inverse"):
            self._inverse = not self._inverse
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((12, 14, 24, 255))

        # Immediate Canvas2D drawing — valid inside the drawing block.
        self._draw_content()

        self.renderer.flush_all()
        self.window.end_drawing()

    def _draw_content(self) -> None:
        canvas = self.canvas
        t = time.perf_counter() - self._t0
        cx = 400.0 + 40.0 * (t % 4.0 - 2.0)
        cy = 240.0
        radius = 90.0

        # Background (unmasked)
        canvas.draw_rectangle(rect=(0, 0, 800, 480), color=(18, 20, 32, 255))

        with canvas.stencil_mode(inverse=self._inverse) as st:
            with st.mask():
                # Invisible mask geometry — only stamps the stencil buffer.
                canvas.draw_circle(
                    center=(cx, cy), radius=radius, color=(255, 255, 255, 255)
                )
            # Content is clipped to (or outside) the circle.
            canvas.draw_rectangle(rect=(40, 40, 720, 400), color=(70, 130, 220, 255))
            canvas.draw_rectangle(rect=(120, 100, 200, 140), color=(220, 90, 70, 255))
            canvas.draw_circle(
                center=(500, 280), radius=60, color=(90, 200, 120, 255)
            )

        mode = "INVERSE (outside)" if self._inverse else "NORMAL (inside)"
        canvas.draw_text(
            text=f"Stencil demo [{mode}]  Space=toggle",
            pos=(12, 12),
            font_size=18,
            color=(230, 235, 255, 255),
        )


def main() -> None:
    app = pu.init(
        StencilApp(),
        default_app_config(
            title="Stencil Mask Example",
            window_width=800,
            window_height=480,
        ),
    )
    app.run()


if __name__ == "__main__":
    main()
