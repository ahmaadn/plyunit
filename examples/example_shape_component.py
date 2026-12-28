"""Gallery showcase for the ``ShapeRenderer`` component and all 6 ``ShapeSpec`` types.

Displays:
- ``RectShapeSpec`` (rounded rectangle with fill + stroke)
- ``CircleShapeSpec``
- ``EllipseShapeSpec``
- ``PolygonShapeSpec``
- ``RingShapeSpec`` (animated arc sweep)
- ``LineShapeSpec``

Controls:
    SPACE   Toggle animation
    ESC     Quit
"""

from __future__ import annotations

import math

import raylib as rl

import plyunit as pu
from examples._helpers import (
    LAYER_UI,
    LAYER_WORLD,
    default_app_config,
    default_graphics_config,
    setup_default_passes,
)

WINDOW_W = 960
WINDOW_H = 540


class ShapeGalleryScene(pu.SceneUnit):
    """Mounts one ``ShapeRenderer`` per ``ShapeSpec`` variant."""

    def __init__(self) -> None:
        super().__init__("ShapeGallery", tags={"main"}, pass_name="world")
        self.rect_node: pu.NodeUnit | None = None
        self.poly_node: pu.NodeUnit | None = None
        self.ring_shape: pu.ShapeRenderer | None = None
        self.circle_shape: pu.ShapeRenderer | None = None
        self.line_node: pu.NodeUnit | None = None

    def on_load(self) -> None:
        # Row 1: Rect, Circle, Ellipse
        self.rect_node = pu.NodeUnit("RectShape")
        self.rect_node.layer = LAYER_WORLD
        self.rect_node.transform.set_position(190.0, 185.0)
        self.rect_node.add_component(
            pu.ShapeRenderer(
                pu.RectShapeSpec(width=140.0, height=90.0, roundness=0.25, segments=8),
                fill_color=(65, 145, 255, 235),
                stroke_color=(190, 225, 255, 255),
                stroke_width=4.0,
                pivot=(70.0, 45.0),
            )
        )
        self.root.attach(self.rect_node)

        circle_node = pu.NodeUnit("CircleShape")
        circle_node.layer = LAYER_WORLD
        circle_node.transform.set_position(480.0, 185.0)
        self.circle_shape = pu.ShapeRenderer(
            pu.CircleShapeSpec(radius=56.0, segments=32),
            fill_color=(255, 105, 135, 235),
            stroke_color=(255, 215, 225, 255),
            stroke_width=4.0,
        )
        circle_node.add_component(self.circle_shape)
        self.root.attach(circle_node)

        ellipse_node = pu.NodeUnit("EllipseShape")
        ellipse_node.layer = LAYER_WORLD
        ellipse_node.transform.set_position(770.0, 185.0)
        ellipse_node.add_component(
            pu.ShapeRenderer(
                pu.EllipseShapeSpec(radius_x=78.0, radius_y=46.0, segments=32),
                fill_color=(90, 225, 165, 235),
                stroke_color=(210, 255, 235, 255),
                stroke_width=3.5,
            )
        )
        self.root.attach(ellipse_node)

        # Row 2: Polygon, Ring, Line
        self.poly_node = pu.NodeUnit("PolygonShape")
        self.poly_node.layer = LAYER_WORLD
        self.poly_node.transform.set_position(190.0, 385.0)
        pentagon = tuple(
            (
                math.cos(i * math.tau / 5 - math.pi * 0.5) * 62.0,
                math.sin(i * math.tau / 5 - math.pi * 0.5) * 62.0,
            )
            for i in range(5)
        )
        self.poly_node.add_component(
            pu.ShapeRenderer(
                pu.PolygonShapeSpec(points=pentagon),
                fill_color=(255, 195, 70, 235),
                stroke_color=(255, 240, 185, 255),
                stroke_width=4.0,
            )
        )
        self.root.attach(self.poly_node)

        ring_node = pu.NodeUnit("RingShape")
        ring_node.layer = LAYER_WORLD
        ring_node.transform.set_position(480.0, 385.0)
        self.ring_shape = pu.ShapeRenderer(
            pu.RingShapeSpec(
                inner_radius=34.0,
                outer_radius=60.0,
                start_angle=0.0,
                end_angle=270.0,
                segments=36,
            ),
            fill_color=(165, 120, 255, 235),
            stroke_color=(230, 215, 255, 255),
            stroke_width=3.0,
        )
        ring_node.add_component(self.ring_shape)
        self.root.attach(ring_node)

        self.line_node = pu.NodeUnit("LineShape")
        self.line_node.layer = LAYER_WORLD
        self.line_node.transform.set_position(770.0, 385.0)
        self.line_node.add_component(
            pu.ShapeRenderer(
                pu.LineShapeSpec(start=(-70.0, -32.0), end=(70.0, 32.0)),
                stroke_color=(85, 225, 255, 255),
                stroke_width=10.0,
            )
        )
        self.root.attach(self.line_node)

        cam = pu.Camera2D(name="MainCamera", size=(WINDOW_W, WINDOW_H), current=True)
        cam.transform.set_position(WINDOW_W * 0.5, WINDOW_H * 0.5)
        self.root.attach(cam)
        cam.reset_smoothing()


class ShapeComponentApp(pu.App):
    """App showcasing all ``ShapeRenderer`` specifications."""

    def on_load(self) -> None:
        setup_default_passes(self.renderer)

        self.input = pu.Input(emit_to_bus=False)
        self.input.bind("toggle_pause", pu.KeyBinding(rl.KEY_SPACE))
        self.input.bind("quit", pu.KeyBinding(rl.KEY_ESCAPE))

        self.text = pu.Text()
        self.text.set_template("ui", "default", size=15)
        self.text["ui"]

        self._time = 0.0
        self._paused = False

        self.scene = ShapeGalleryScene()
        self.scene_manager.push(self.scene)

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        if self.input.is_pressed("quit"):
            self.quit()
            return
        if self.input.is_pressed("toggle_pause"):
            self._paused = not self._paused

        if not self._paused:
            self._time += dt
            if self.scene.rect_node is not None:
                self.scene.rect_node.transform.set_rotation(
                    math.sin(self._time * 1.4) * 16.0
                )
            if self.scene.poly_node is not None:
                self.scene.poly_node.transform.set_rotation(self._time * 36.0)
            if self.scene.line_node is not None:
                self.scene.line_node.transform.set_rotation(
                    math.sin(self._time * 2.0) * 28.0
                )
            if self.scene.circle_shape is not None:
                self.scene.circle_shape.stroke_width = (
                    4.0 + math.sin(self._time * 3.0) * 2.5
                )
            if self.scene.ring_shape is not None:
                end_angle = 90.0 + (math.sin(self._time * 1.7) * 0.5 + 0.5) * 265.0
                self.scene.ring_shape.set_shape(
                    pu.RingShapeSpec(
                        inner_radius=34.0,
                        outer_radius=60.0,
                        start_angle=-90.0,
                        end_angle=-90.0 + end_angle,
                        segments=36,
                    )
                )

        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((16, 20, 30, 255))
        self.scene_manager.render(self.renderer)

        state = "PAUSED" if self._paused else "RUNNING"
        self.text.render(
            f"ShapeRenderer Component  [{state}]  |  SPACE: Pause  |  ESC: Quit",
            pos=(20, 18),
            color=(220, 234, 252, 255),
            pass_name="ui",
            font_size=15,
            layer=LAYER_UI,
            screen_space=True,
        )
        labels = [
            ("RectShapeSpec", 136, 266),
            ("CircleShapeSpec", 422, 266),
            ("EllipseShapeSpec", 708, 266),
            ("PolygonShapeSpec", 126, 466),
            ("RingShapeSpec", 428, 466),
            ("LineShapeSpec", 718, 466),
        ]
        for text, x, y in labels:
            self.text.render(
                text,
                pos=(x, y),
                color=(180, 205, 235, 220),
                pass_name="ui",
                font_size=15,
                layer=LAYER_UI,
                screen_space=True,
            )

        self.renderer.flush_all()
        self.window.end_drawing()


def main() -> None:
    app = pu.init(
        ShapeComponentApp(),
        default_app_config(
            title="ShapeRenderer Component Example",
            window_width=WINDOW_W,
            window_height=WINDOW_H,
            target_fps=60,
            graphics=default_graphics_config(
                virtual_size=(WINDOW_W, WINDOW_H),
                scale_mode=pu.ScaleMode.LETTERBOX,
                stretch_mode=pu.StretchMode.CANVAS_ITEMS,
                vsync=True,
                msaa_4x=True,
                map_mouse=True,
            ),
        ),
        asset=None,
        animations=None,
    )
    app.run()


if __name__ == "__main__":
    main()
