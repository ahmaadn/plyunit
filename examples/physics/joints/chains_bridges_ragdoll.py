"""15 — Chains, Suspension Bridge & Ragdolls Scene."""

from __future__ import annotations

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import PhysicsExampleScene


class ChainsBridgesScene(PhysicsExampleScene):
    """Suspension bridge of pin-jointed NodeUnits with ragdoll and boulder drops."""

    default_iterations = 6
    control_hint = "LMB: Drop boulder | RMB: Drop ragdoll"

    def build_scene(self) -> None:
        self._build_bridge(start_x=410.0, y=450.0, links=22, span=32.0)
        self._build_ragdoll(690.0, 240.0, start_now=False)
        self._build_ragdoll(880.0, 200.0, start_now=False)

    def _build_bridge(
        self, *, start_x: float, y: float, links: int, span: float
    ) -> None:
        left_n, left_b = self.spawn_body(
            "LeftPost",
            position=(start_x, y),
            body_type=pu.BodyType.KINEMATIC,
            shapes=[pu.BoxShape(width=20.0, height=20.0, friction=0.8)],
        )
        right_n, right_b = self.spawn_body(
            "RightPost",
            position=(start_x + (links + 1) * span, y),
            body_type=pu.BodyType.KINEMATIC,
            shapes=[pu.BoxShape(width=20.0, height=20.0, friction=0.8)],
        )
        prev_n, prev_b = left_n, left_b
        for i in range(links):
            plank_n, plank_b = self.spawn_body(
                f"Plank_{i}",
                position=(start_x + (i + 1) * span, y),
                shapes=[pu.BoxShape(width=span * 0.85, height=10.0, friction=0.7)],
                mass=1.0,
                fill=(182, 134, 86, 235),
                border=(238, 202, 152, 255),
            )
            self.add_pin_joint(
                prev_n,
                prev_b,
                plank_n,
                plank_b,
                anchor_a=(span * 0.5, 0.0),
                anchor_b=(-span * 0.5, 0.0),
            )
            prev_n, prev_b = plank_n, plank_b
        self.add_pin_joint(
            prev_n,
            prev_b,
            right_n,
            right_b,
            anchor_a=(span * 0.5, 0.0),
            anchor_b=(-span * 0.5, 0.0),
        )

    def _build_ragdoll(self, x: float, y: float, *, start_now: bool) -> None:
        head_n, head_b = self.spawn_body(
            "Head",
            position=(x, y - 36.0),
            shapes=[pu.CircleShape(radius=10.0, friction=0.5)],
            mass=1.0,
            start_now=start_now,
        )
        torso_n, torso_b = self.spawn_body(
            "Torso",
            position=(x, y),
            shapes=[pu.BoxShape(width=20.0, height=34.0, friction=0.5)],
            mass=2.5,
            start_now=start_now,
        )
        l_arm_n, l_arm_b = self.spawn_body(
            "LArm",
            position=(x - 20.0, y - 8.0),
            shapes=[pu.BoxShape(width=22.0, height=8.0, friction=0.5)],
            mass=0.7,
            start_now=start_now,
        )
        r_arm_n, r_arm_b = self.spawn_body(
            "RArm",
            position=(x + 20.0, y - 8.0),
            shapes=[pu.BoxShape(width=22.0, height=8.0, friction=0.5)],
            mass=0.7,
            start_now=start_now,
        )
        l_leg_n, l_leg_b = self.spawn_body(
            "LLeg",
            position=(x - 7.0, y + 32.0),
            shapes=[pu.BoxShape(width=9.0, height=28.0, friction=0.5)],
            mass=1.0,
            start_now=start_now,
        )
        r_leg_n, r_leg_b = self.spawn_body(
            "RLeg",
            position=(x + 7.0, y + 32.0),
            shapes=[pu.BoxShape(width=9.0, height=28.0, friction=0.5)],
            mass=1.0,
            start_now=start_now,
        )
        self.add_pin_joint(
            head_n,
            head_b,
            torso_n,
            torso_b,
            anchor_a=(0.0, 10.0),
            anchor_b=(0.0, -18.0),
        )
        self.add_pin_joint(
            torso_n,
            torso_b,
            l_arm_n,
            l_arm_b,
            anchor_a=(-10.0, -10.0),
            anchor_b=(10.0, 0.0),
        )
        self.add_pin_joint(
            torso_n,
            torso_b,
            r_arm_n,
            r_arm_b,
            anchor_a=(10.0, -10.0),
            anchor_b=(-10.0, 0.0),
        )
        self.add_pin_joint(
            torso_n,
            torso_b,
            l_leg_n,
            l_leg_b,
            anchor_a=(-6.0, 17.0),
            anchor_b=(0.0, -14.0),
        )
        self.add_pin_joint(
            torso_n,
            torso_b,
            r_leg_n,
            r_leg_b,
            anchor_a=(6.0, 17.0),
            anchor_b=(0.0, -14.0),
        )

    def on_world_click(self, x: float, y: float, *, right: bool) -> None:
        if right:
            self._build_ragdoll(x, y, start_now=True)
        else:
            self.spawn_body(
                "Boulder",
                position=(x, y),
                shapes=[pu.CircleShape(radius=22.0, friction=0.5)],
                mass=18.0,
                fill=(185, 110, 95, 240),
                border=(245, 200, 185, 255),
                start_now=True,
            )

    def draw_controls(self) -> None:
        if imgui.button("Drop Boulder"):
            self.on_world_click(760.0, 160.0, right=False)
        imgui.same_line()
        if imgui.button("Drop Ragdoll"):
            self.on_world_click(760.0, 160.0, right=True)
