"""Interactive showcase for the ``VisibleOnScreenNotifier2D`` node.

Displays multiple world targets each with a ``VisibleOnScreenNotifier2D``
child. Moving the camera fires ``screen_entered`` and ``screen_exited``
signals and updates a live status summary.

Controls:
    WASD / Arrow   Pan camera
    R              Reset camera
    ESC            Quit
"""

from __future__ import annotations

import plyunit as pu
from examples._helpers import (
    LAYER_BACKGROUND,
    LAYER_UI,
    LAYER_WORLD,
    default_app_config,
    default_graphics_config,
    setup_default_passes,
)
from plyunit import Canvas2D

WINDOW_W = 960
WINDOW_H = 540


class Beacon(pu.NodeUnit):
    """World beacon tracked by a ``VisibleOnScreenNotifier2D`` child."""

    def __init__(self, label: str, x: float, y: float) -> None:
        super().__init__(name=label)
        self.label = label
        self.layer = LAYER_WORLD
        self.transform.set_position(x, y)
        self.entered = 0
        self.exited = 0
        self.notifier = pu.VisibleOnScreenNotifier2D(
            name=f"{label}_Notifier",
            rect=(-36.0, -36.0, 72.0, 72.0),
            margin=-40.0,  # inset slightly so transitions are visible on screen
        )
        self.notifier.screen_entered.connect(self._on_entered)
        self.notifier.screen_exited.connect(self._on_exited)
        self.attach(self.notifier)

    def _on_entered(self) -> None:
        self.entered += 1

    def _on_exited(self) -> None:
        self.exited += 1

    def draw(self, canvas: Canvas2D) -> None:
        x, y = self.world_transform_lerp().position
        visible = self.notifier.is_on_screen()
        fill = (90, 235, 165, 235) if visible else (255, 110, 120, 180)
        canvas.draw_rectangle(
            rect=(x - 36.0, y - 36.0, 72.0, 72.0),
            color=fill,
            roundness=0.18,
            segments=6,
        )
        canvas.draw_text(
            text=f"{self.label}\nin={self.entered} out={self.exited}",
            pos=(x - 30.0, y - 16.0),
            font_size=13,
            color=(14, 18, 28, 255),
        )


class WorldBoundsFrame(pu.NodeUnit):
    """Draws the inset notifier detection frame relative to the camera view."""

    def __init__(self, scene: VisibilityScene) -> None:
        super().__init__(name="ViewFrame")
        self.layer = LAYER_BACKGROUND + 20
        self._scene = scene

    def get_render_bounds(self) -> tuple[float, float, float, float] | None:
        cam = self._scene.camera
        if cam is None:
            return None
        left, top, right, bottom = cam.get_view_rect()
        return (left, top, right - left, bottom - top)

    def draw(self, canvas: Canvas2D) -> None:
        cam = self._scene.camera
        if cam is None:
            return
        left, top, right, bottom = cam.get_view_rect()
        inset = 40.0
        canvas.draw_rectangle(
            rect=(
                left + inset,
                top + inset,
                (right - left) - inset * 2.0,
                (bottom - top) - inset * 2.0,
            ),
            color=(110, 200, 255, 160),
            outline_only=True,
            thickness=2.0,
        )


class VisibilityScene(pu.SceneUnit):
    """Places beacons around the world and observes camera crossings."""

    def __init__(self) -> None:
        super().__init__("VisibilityDemo", tags={"main"}, pass_name="world")
        self.camera: pu.Camera2D | None = None
        self.beacons: list[Beacon] = []

    def on_load(self) -> None:
        grid = pu.NodeUnit("Grid")
        grid.layer = LAYER_BACKGROUND
        grid.get_render_bounds = lambda: (-600.0, -600.0, 2400.0, 1800.0)

        def _draw_grid(canvas: Canvas2D) -> None:
            for gx in range(-600, 1800, 100):
                canvas.draw_line(
                    start=(gx, -600),
                    end=(gx, 1200),
                    color=(34, 46, 68, 120),
                )

        grid.draw = _draw_grid
        self.root.attach(grid)

        coords = [
            ("Center", 480.0, 270.0),
            ("Left", 110.0, 270.0),
            ("Right", 850.0, 270.0),
            ("FarWest", -120.0, 220.0),
            ("FarEast", 1120.0, 310.0),
            ("North", 480.0, -40.0),
            ("South", 480.0, 580.0),
        ]
        for label, x, y in coords:
            beacon = Beacon(label, x, y)
            self.beacons.append(beacon)
            self.root.attach(beacon)

        self.root.attach(WorldBoundsFrame(self))

        self.camera = pu.Camera2D(
            name="MainCamera",
            size=(WINDOW_W, WINDOW_H),
            current=True,
            position_smoothing_speed=10.0,
        )
        self.camera.transform.set_position(WINDOW_W * 0.5, WINDOW_H * 0.5)
        self.root.attach(self.camera)
        self.camera.reset_smoothing()


class VisibilityApp(pu.App):
    """App showcasing ``VisibleOnScreenNotifier2D`` signals."""

    def on_load(self) -> None:
        setup_default_passes(self.renderer)

        self.input = pu.Input(emit_to_bus=False)
        self.input.bind_axis(
            "cam_x",
            negative=(pu.KeyBinding.KEY_A, pu.KeyBinding.KEY_LEFT),
            positive=(pu.KeyBinding.KEY_D, pu.KeyBinding.KEY_RIGHT),
        )
        self.input.bind_axis(
            "cam_y",
            negative=(pu.KeyBinding.KEY_W, pu.KeyBinding.KEY_UP),
            positive=(pu.KeyBinding.KEY_S, pu.KeyBinding.KEY_DOWN),
        )
        self.input.bind("reset", pu.KeyBinding.KEY_R)
        self.input.bind("quit", pu.KeyBinding.KEY_ESCAPE)

        self.text = pu.Text()
        self.text.set_template("ui", "default", size=15)
        self.text["ui"]

        self.scene = VisibilityScene()
        self.scene_manager.push(self.scene)

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        if self.input.is_pressed("quit"):
            self.quit()
            return
        if self.input.is_pressed("reset") and self.scene.camera is not None:
            self.scene.camera.transform.set_position(WINDOW_W * 0.5, WINDOW_H * 0.5)
            self.scene.camera.reset_smoothing()

        if self.scene.camera is not None:
            dx = self.input.get_axis("cam_x")
            dy = self.input.get_axis("cam_y")
            if dx != 0.0 or dy != 0.0:
                cx, cy = self.scene.camera.transform.local.position
                self.scene.camera.transform.set_position(
                    cx + dx * 300.0 * dt,
                    cy + dy * 300.0 * dt,
                )

        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        if self.scene.camera is not None:
            self.scene.camera.update(self.window.unscaled_dt)

        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((14, 18, 28, 255))
        self.scene_manager.render(self.renderer)

        on_count = sum(1 for b in self.scene.beacons if b.notifier.is_on_screen())
        total = len(self.scene.beacons)
        self.text.render(
            f"VisibleOnScreenNotifier2D  |  Visible: {on_count}/{total}  "
            "(blue frame = margin=-40)\n"
            "WASD/Arrows: Pan Camera  |  R: Reset  |  ESC: Quit",
            pos=(20, 18),
            color=(220, 236, 255, 255),
            pass_name="ui",
            font_size=15,
            layer=LAYER_UI,
            screen_space=True,
        )

        self.renderer.flush_all()
        self.window.end_drawing()


def main() -> None:
    app = pu.init(
        VisibilityApp(),
        default_app_config(
            title="VisibleOnScreenNotifier2D Example",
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
