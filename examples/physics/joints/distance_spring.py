"""14 — Distance / Spring Joint Stiffness & Damping Scene."""

from __future__ import annotations

import math

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene


class DistanceSpringScene(PhysicsExampleScene):
    """Compare spring stiffness lanes side-by-side plus a live tunable spring."""

    persisted_attrs = ("_custom_stiffness", "_custom_damping")

    def build_scene(self) -> None:
        self._custom_stiffness = 1000.0
        self._custom_damping = 5.0
        self.restore_controls()
        self._pairs: list[tuple[str, pu.NodeUnit, pu.NodeUnit]] = []

        for i, k in enumerate((100.0, 1000.0, 50000.0)):
            x = 500.0 + i * 210.0
            self._spawn_spring(f"k={k:g}", x, 180.0, 120.0, stiffness=k, damping=5.0)
            self.add_label(f"k={k:g}", x - 28.0, 142.0)

        self._spawn_spring(
            "Custom",
            1120.0,
            180.0,
            120.0,
            stiffness=self._custom_stiffness,
            damping=self._custom_damping,
            start_now=False,
        )
        self.add_label("Custom", 1094.0, 142.0, color=(130, 225, 255, 255))

    def _spawn_spring(
        self,
        label: str,
        x: float,
        y: float,
        rest_len: float,
        *,
        stiffness: float,
        damping: float,
        start_now: bool = False,
    ) -> None:
        top_n, top_b = self.spawn_body(
            f"{label}_Top",
            position=(x, y),
            body_type=pu.BodyType.KINEMATIC,
            shapes=[pu.CircleShape(radius=8.0, friction=0.0)],
            show_sleep=False,
            start_now=start_now,
        )
        bot_n, bot_b = self.spawn_body(
            f"{label}_Bot",
            position=(x, y + rest_len),
            shapes=[pu.CircleShape(radius=16.0, friction=0.0)],
            mass=10.0,
            start_now=start_now,
        )
        self.add_distance_joint(
            top_n,
            top_b,
            bot_n,
            bot_b,
            rest_length=rest_len,
            stiffness=stiffness,
            damping=damping,
        )
        self._pairs.append((label, top_n, bot_n))

    def draw_controls(self) -> None:
        _, self._custom_stiffness = imgui.slider_float(
            "Custom Stiffness", self._custom_stiffness, 10.0, 50000.0, "%.0f"
        )
        _, self._custom_damping = imgui.slider_float(
            "Custom Damping", self._custom_damping, 0.0, 40.0, "%.1f"
        )
        if imgui.button("Respawn Custom"):
            self._spawn_spring(
                "Custom",
                1120.0,
                180.0,
                120.0,
                stiffness=self._custom_stiffness,
                damping=self._custom_damping,
                start_now=True,
            )
        imgui.separator()
        for label, top_n, bot_n in self._pairs:
            pt = top_n.transform.world.position
            pb = bot_n.transform.world.position
            dist = math.hypot(pb[0] - pt[0], pb[1] - pt[1])
            imgui.text(f"{label}: L={dist:.1f} px (rest 120.0)")
