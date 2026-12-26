"""23 — Extreme Mass Ratios Scene."""

from __future__ import annotations

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene


class MassRatioScene(PhysicsExampleScene):
    """Compare heavy blocks crushing light blocks from 1:10 to 1:100000."""

    def build_scene(self) -> None:
        self.add_box_arena(friction=0.8)
        for i, ratio in enumerate((10, 100, 1000, 10000, 100000)):
            x = 450.0 + i * 175.0
            self.spawn_body(
                f"Light_{ratio}",
                position=(x, 650.0),
                shapes=[pu.BoxShape(width=34.0, height=34.0, friction=0.8)],
                mass=1.0,
                fill=(92, 210, 132, 230),
            )
            self.spawn_body(
                f"Heavy_{ratio}",
                position=(x, 300.0),
                shapes=[pu.BoxShape(width=62.0, height=62.0, friction=0.8)],
                mass=float(ratio),
                fill=(235, 118, 92, 230),
                border=(255, 210, 195, 255),
            )
            self.add_label(f"1 : {ratio}", x - 34.0, 148.0)

    def draw_controls(self) -> None:
        imgui.text_wrapped(
            "Adjust Solver -> Iterations above and press Reset to compare penetration."
        )
        if imgui.button("Re-drop Stacks"):
            self.app_host.open_example(self.meta.slug)
