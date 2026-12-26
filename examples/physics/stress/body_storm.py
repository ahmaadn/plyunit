"""22 — Body Storm Scene (Bulk vs NodeUnit Component Mode)."""

from __future__ import annotations

import random

from imgui_bundle import imgui

import plyunit as pu
from examples.physics._scene import SIDEBAR_WIDTH, PhysicsExampleScene
from plyunit.rendering.canvas import Canvas2D


class BodyStormScene(PhysicsExampleScene):
    """Compare bulk Physics.create_body handles vs NodeUnit + PhysicsBody components."""

    control_hint = "LMB: Spawn burst at cursor"
    persisted_attrs = ("_mode", "_burst")

    def build_scene(self) -> None:
        self._rng = random.Random(7)
        self._bulk_handles: list[
            tuple[pu.PhysicsHandle, str, float, tuple[int, int, int, int]]
        ] = []
        self._component_nodes: list[pu.NodeUnit] = []
        self._mode = 0  # 0 = bulk, 1 = component
        self._burst = 100
        self.restore_controls()
        self.add_box_arena(friction=0.6)

        bulk_node = pu.NodeUnit(name="BulkBodiesLayer")
        bulk_node.layer = 125
        bulk_node.draw = self._draw_bulk
        bulk_node.enable_custom_draw()
        self.root.attach(bulk_node)

        self._spawn_burst(780.0, 180.0, 200)

    def _spawn_burst(
        self, cx: float, cy: float, count: int, *, start_now: bool = True
    ) -> None:
        for i in range(count):
            if self.physics.body_count >= 10000:
                break
            x = max(
                SIDEBAR_WIDTH + 34.0,
                min(1220.0, cx + self._rng.uniform(-180.0, 180.0)),
            )
            y = max(70.0, min(320.0, cy + self._rng.uniform(-80.0, 80.0)))
            is_circle = (i % 2) == 0
            shape: pu.PhysicsShape = (
                pu.CircleShape(radius=7.0, friction=0.4)
                if is_circle
                else pu.BoxShape(width=14.0, height=14.0, friction=0.5)
            )
            color = (82, 208, 128, 225) if is_circle else (90, 168, 245, 225)
            if self._mode == 0:
                h = self.physics.create_body(
                    position=(x, y),
                    body_type=pu.BodyType.DYNAMIC,
                    shapes=[shape],
                    mass=1.0,
                )
                self._bulk_handles.append((
                    h,
                    "circle" if is_circle else "box",
                    7.0,
                    color,
                ))
            else:
                node, _ = self.spawn_body(
                    "StormNode",
                    position=(x, y),
                    shapes=[shape],
                    mass=1.0,
                    fill=color,
                    start_now=start_now,
                )
                self._component_nodes.append(node)

    def _draw_bulk(self, canvas: Canvas2D) -> None:
        centers: list[tuple[float, float]] = []
        radii: list[float] = []
        c_cols: list[tuple[int, int, int, int]] = []
        rects: list[tuple[float, float, float, float]] = []
        r_cols: list[tuple[int, int, int, int]] = []
        for h, kind, half, col in self._bulk_handles:
            pos = self.physics.get_position(h)
            if pos is None:
                continue
            if kind == "circle":
                centers.append(pos)
                radii.append(half)
                c_cols.append(col)
            else:
                rects.append((pos[0] - half, pos[1] - half, half * 2.0, half * 2.0))
                r_cols.append(col)
        if centers:
            canvas.draw_circle_batch(centers=centers, radii=radii, colors=c_cols)
        if rects:
            canvas.draw_rectangle_batch(rects=rects, colors=r_cols)

    def on_unload(self) -> None:
        if self._bulk_handles:
            self.physics.destroy_body_batch([h for h, _, _, _ in self._bulk_handles])
            self._bulk_handles.clear()
        self._component_nodes.clear()
        super().on_unload()

    def on_world_click(self, x: float, y: float, *, right: bool) -> None:
        _ = right
        self._spawn_burst(x, y, self._burst, start_now=True)

    def draw_controls(self) -> None:
        _, self._mode = imgui.radio_button("Bulk Handles", self._mode, 0)
        imgui.same_line()
        _, self._mode = imgui.radio_button("NodeUnits", self._mode, 1)
        _, self._burst = imgui.slider_int("Burst Size", self._burst, 25, 500)
        if imgui.button("Spawn Burst"):
            self._spawn_burst(780.0, 160.0, self._burst, start_now=True)
        imgui.same_line()
        if imgui.button("Clear All"):
            self.app_host.reset_current()
        imgui.text(
            f"Bulk: {len(self._bulk_handles)} | Nodes: {len(self._component_nodes)}"
        )
        imgui.push_style_color(imgui.Col_.text, imgui.ImVec4(0.60, 0.65, 0.72, 1.0))
        imgui.text_wrapped("Scaling ramp: benchmarks/physics_suite_benchmark.py")
        imgui.pop_style_color()
