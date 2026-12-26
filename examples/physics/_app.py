"""Single plyunit App hosting the ImGui menu and all physics SceneUnits."""

from __future__ import annotations

import importlib
from typing import cast

import plyunit as pu
from examples._helpers import default_app_config, setup_default_passes
from examples.physics._launcher import LauncherScene
from examples.physics._registry import EXAMPLES, by_slug
from examples.physics._scene import (
    BG_COLOR,
    WORLD_HEIGHT,
    WORLD_WIDTH,
    PhysicsExampleScene,
)


def load_scene_class(target: str) -> type[PhysicsExampleScene]:
    module_name, attr = target.split(":", 1)
    module = importlib.import_module(module_name)
    return cast("type[PhysicsExampleScene]", getattr(module, attr))


class PhysicsSuiteApp(pu.App):
    """Application orchestrating the ImGui launcher and physics example scenes."""

    def __init__(self, *, initial_slug: str | None = None) -> None:
        super().__init__()
        self._initial_slug = initial_slug
        self.paused = False
        self.stepping_once = False
        self._physics_connected = True

    def on_load(self) -> None:
        setup_default_passes(self.renderer)
        pu.Input()
        pu.Mouse()
        if self._initial_slug is not None:
            self.open_example(self._initial_slug)
        else:
            self.open_launcher()

    def set_paused(self, paused: bool) -> None:
        if self.paused == paused:
            return
        self.paused = paused
        physics = self.one_or_none("@Physics", scope="global")
        if physics is None:
            return
        if paused and self._physics_connected:
            physics.on_detach(self)
            self._physics_connected = False
        elif not paused and not self._physics_connected:
            physics.on_attach(self)
            self._physics_connected = True

    def request_single_step(self) -> None:
        self.set_paused(True)
        self.stepping_once = True

    def open_launcher(self) -> None:
        self.set_paused(False)
        self.scene_manager.change(LauncherScene(self))

    def open_example(self, slug: str) -> None:
        meta = by_slug(slug)
        scene_cls = load_scene_class(meta.target)
        self.set_paused(False)
        self.scene_manager.change(scene_cls(self, meta))

    def step_example(self, delta: int, current_number: int) -> None:
        idx = current_number - 1
        nxt = EXAMPLES[(idx + delta) % len(EXAMPLES)]
        self.open_example(nxt.slug)

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()
        if self.paused and self.stepping_once:
            physics: pu.Physics = self.one("@Physics", scope="global")
            physics.step(dt)
            self.stepping_once = False

    def update(self, dt: float) -> None:
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background(BG_COLOR)
        self.scene_manager.render(self.renderer)
        self.renderer.flush_all()
        imgui_service = self.one_or_none("@ImGui", scope="global")
        if imgui_service is not None:
            imgui_service.frame(dt)
        self.window.end_drawing()


def run_physics_examples(initial_slug: str | None = None) -> None:
    """Launch the interactive physics menu or a specific physics example."""
    title = "Plyunit Physics Examples"
    if initial_slug is not None:
        meta = by_slug(initial_slug)
        title = f"Plyunit Physics [{meta.number:02d}] {meta.title}"
        initial_slug = meta.slug
    app = pu.init(
        PhysicsSuiteApp(initial_slug=initial_slug),
        default_app_config(
            title=title,
            window_width=int(WORLD_WIDTH),
            window_height=int(WORLD_HEIGHT),
            physics=pu.PhysicsConfig(gravity=(0.0, 900.0)),
            imgui=pu.ImGuiConfig(enabled=True, dark_style=True, no_ini=True),
        ),
    )
    app.run()
