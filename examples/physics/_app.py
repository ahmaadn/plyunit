"""Single plyunit App with a persistent web-style left navigation sidebar."""

from __future__ import annotations

import importlib
from typing import Any, cast

import raylib as rl
from imgui_bundle import imgui

import plyunit as pu
from examples._helpers import default_app_config, setup_default_passes
from examples.physics._registry import CATEGORIES, EXAMPLES, ExampleMeta, by_slug
from examples.physics._scene import (
    BG_COLOR,
    SIDEBAR_WIDTH,
    WORLD_HEIGHT,
    WORLD_WIDTH,
    PhysicsExampleScene,
)


def load_scene_class(target: str) -> type[PhysicsExampleScene]:
    module_name, attr = target.split(":", 1)
    module = importlib.import_module(module_name)
    return cast("type[PhysicsExampleScene]", getattr(module, attr))


class PhysicsSuiteApp(pu.App):
    """Application hosting a persistent ImGui left sidebar and physics SceneUnits."""

    def __init__(self, *, initial_slug: str | None = None) -> None:
        super().__init__()
        self._initial_slug = initial_slug or EXAMPLES[0].slug
        self._current_slug: str = self._initial_slug
        self._current_number: int = by_slug(self._initial_slug).number
        self._current_scene: PhysicsExampleScene | None = None
        self._saved_states: dict[str, dict[str, Any]] = {}
        self._search = ""
        self._sidebar_open = True
        self._imgui: pu.ImGui | None = None
        self.paused = False
        self.stepping_once = False
        self._physics_connected = True

    def on_load(self) -> None:
        setup_default_passes(self.renderer)
        pu.Input()
        pu.Mouse()
        self._imgui = self.one("@ImGui", scope="global")
        self._imgui.add_draw(self._draw_sidebar)
        self.open_example(self._initial_slug)

    def on_unload(self) -> None:
        if self._imgui is not None:
            self._imgui.remove_draw(self._draw_sidebar)
            self._imgui = None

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

    def open_example(self, slug: str, *, keep_state: bool = False) -> None:
        meta = by_slug(slug)
        scene_cls = load_scene_class(meta.target)
        initial_state: dict[str, Any] | None = None
        if keep_state:
            if (
                self._current_scene is not None
                and self._current_scene.meta.slug == meta.slug
            ):
                initial_state = self._current_scene.capture_state()
                self._saved_states[meta.slug] = initial_state
            else:
                initial_state = self._saved_states.get(meta.slug)
        else:
            self._saved_states.pop(meta.slug, None)
        self._current_slug = meta.slug
        self._current_number = meta.number
        self.set_paused(False)
        scene = scene_cls(self, meta, initial_state=initial_state)
        self._current_scene = scene
        self.scene_manager.change(scene)

    def reset_current(self) -> None:
        """Rebuild the active scene while preserving Solver, Debug, and Controls."""
        self.open_example(self._current_slug, keep_state=True)

    def reset_defaults(self) -> None:
        """Rebuild the active scene back to its original default state."""
        self.open_example(self._current_slug, keep_state=False)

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
        if (
            self._imgui is not None
            and not self._imgui.want_capture_keyboard()
            and rl.IsKeyPressed(rl.KEY_B)
        ):
            self._sidebar_open = not self._sidebar_open

        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background(BG_COLOR)
        self.scene_manager.render(self.renderer)
        self.renderer.flush_all()
        if self._imgui is not None:
            self._imgui.frame(dt)
        self.window.end_drawing()

    # ------------------------------------------------------------------
    # Persistent web-style left navigation sidebar
    # ------------------------------------------------------------------

    def _matches_search(self, meta: ExampleMeta, query: str) -> bool:
        if not query:
            return True
        return (
            query in meta.slug.lower()
            or query in meta.title.lower()
            or query in meta.category.lower()
            or query in meta.summary.lower()
        )

    def _draw_sidebar(self) -> None:
        io = imgui.get_io()
        if not self._sidebar_open:
            imgui.set_next_window_pos(imgui.ImVec2(10.0, 10.0), imgui.Cond_.always)
            flags = (
                imgui.WindowFlags_.no_title_bar
                | imgui.WindowFlags_.always_auto_resize
                | imgui.WindowFlags_.no_move
            )
            if imgui.begin("##SidebarToggle", None, flags)[0] and imgui.button(
                "Scenes (B)"
            ):
                self._sidebar_open = True
            imgui.end()
            return

        display_h = max(240.0, io.display_size.y)
        imgui.set_next_window_pos(imgui.ImVec2(0.0, 0.0), imgui.Cond_.always)
        imgui.set_next_window_size(
            imgui.ImVec2(SIDEBAR_WIDTH, display_h), imgui.Cond_.always
        )
        flags = (
            imgui.WindowFlags_.no_title_bar
            | imgui.WindowFlags_.no_resize
            | imgui.WindowFlags_.no_move
            | imgui.WindowFlags_.no_collapse
        )
        imgui.push_style_var(imgui.StyleVar_.window_rounding, 0.0)
        opened, _ = imgui.begin("###PhysicsSidebar", None, flags)
        if opened:
            # Brand header + collapse button
            imgui.text_colored(imgui.ImVec4(0.58, 0.80, 1.0, 1.0), "Plyunit Physics")
            imgui.same_line(SIDEBAR_WIDTH - 42.0)
            if imgui.small_button("<<##hide_sidebar"):
                self._sidebar_open = False
            imgui.text_disabled(f"{len(EXAMPLES)} scenes  |  B: toggle")
            imgui.separator()

            # Search bar
            search_w = max(80.0, SIDEBAR_WIDTH - 60.0)
            imgui.set_next_item_width(search_w)
            _, self._search = imgui.input_text_with_hint(
                "##scene_search", "Filter scenes...", self._search
            )
            imgui.same_line()
            if imgui.button("x##clear_search"):
                self._search = ""
            imgui.spacing()

            # Scrollable categorized navigation list
            footer_h = 66.0
            list_h = max(80.0, imgui.get_content_region_avail().y - footer_h)
            if imgui.begin_child("##sidebar_nav", imgui.ImVec2(0.0, list_h), 0):
                query = self._search.strip().lower()
                shown_any = False
                for cat in CATEGORIES:
                    items = [
                        m
                        for m in EXAMPLES
                        if m.category == cat and self._matches_search(m, query)
                    ]
                    if not items:
                        continue
                    shown_any = True
                    hdr_flags = imgui.TreeNodeFlags_.default_open
                    imgui.push_style_color(
                        imgui.Col_.text, imgui.ImVec4(0.68, 0.76, 0.90, 1.0)
                    )
                    expanded = imgui.collapsing_header(
                        f"{cat.upper()} ({len(items)})##cat_{cat}", hdr_flags
                    )
                    imgui.pop_style_color()
                    if expanded:
                        for meta in items:
                            is_active = meta.slug == self._current_slug
                            if is_active:
                                imgui.push_style_color(
                                    imgui.Col_.header,
                                    imgui.ImVec4(0.19, 0.43, 0.78, 0.95),
                                )
                                imgui.push_style_color(
                                    imgui.Col_.header_hovered,
                                    imgui.ImVec4(0.24, 0.49, 0.84, 1.0),
                                )
                                imgui.push_style_color(
                                    imgui.Col_.text,
                                    imgui.ImVec4(1.0, 1.0, 1.0, 1.0),
                                )
                            label = (
                                f"  {meta.number:02d}  {meta.title}##nav_{meta.slug}"
                            )
                            clicked, _ = imgui.selectable(
                                label, is_active, 0, imgui.ImVec2(0.0, 22.0)
                            )
                            if is_active:
                                imgui.pop_style_color(3)
                            if imgui.is_item_hovered():
                                imgui.set_tooltip(f"{meta.slug}\n{meta.summary}")
                            if clicked and not is_active:
                                self.open_example(meta.slug)
                        imgui.spacing()
                if not shown_any:
                    imgui.text_disabled("No matching scenes.")
            imgui.end_child()

            # Pinned footer controls
            imgui.separator()
            if imgui.button("Prev", imgui.ImVec2(58.0, 0.0)):
                self.step_example(-1, self._current_number)
            imgui.same_line()
            if imgui.button("Next", imgui.ImVec2(58.0, 0.0)):
                self.step_example(1, self._current_number)
            imgui.same_line()
            if imgui.button("Reset", imgui.ImVec2(0.0, 0.0)):
                self.reset_current()

            pause_label = "Resume (P)" if self.paused else "Pause (P)"
            if imgui.button(pause_label, imgui.ImVec2(98.0, 0.0)):
                self.set_paused(not self.paused)
            imgui.same_line()
            if imgui.button("Step", imgui.ImVec2(58.0, 0.0)):
                self.request_single_step()
            imgui.same_line()
            if imgui.button("Defaults", imgui.ImVec2(0.0, 0.0)):
                self.reset_defaults()

        imgui.end()
        imgui.pop_style_var()

    def _matches_search(self, meta: ExampleMeta, query: str) -> bool:
        if not query:
            return True
        return (
            query in meta.slug.lower()
            or query in meta.title.lower()
            or query in meta.category.lower()
            or query in meta.summary.lower()
        )

    def _draw_sidebar(self) -> None:
        io = imgui.get_io()
        if not self._sidebar_open:
            imgui.set_next_window_pos(imgui.ImVec2(10.0, 10.0), imgui.Cond_.always)
            flags = (
                imgui.WindowFlags_.no_title_bar
                | imgui.WindowFlags_.always_auto_resize
                | imgui.WindowFlags_.no_move
            )
            if imgui.begin("##SidebarToggle", None, flags)[0] and imgui.button(
                "Scenes (B)"
            ):
                self._sidebar_open = True
            imgui.end()
            return

        display_h = max(240.0, io.display_size.y)
        imgui.set_next_window_pos(imgui.ImVec2(0.0, 0.0), imgui.Cond_.always)
        imgui.set_next_window_size(
            imgui.ImVec2(SIDEBAR_WIDTH, display_h), imgui.Cond_.always
        )
        flags = (
            imgui.WindowFlags_.no_title_bar
            | imgui.WindowFlags_.no_resize
            | imgui.WindowFlags_.no_move
            | imgui.WindowFlags_.no_collapse
        )
        imgui.push_style_var(imgui.StyleVar_.window_rounding, 0.0)
        opened, _ = imgui.begin("###PhysicsSidebar", None, flags)
        if opened:
            # Brand header + collapse button
            imgui.text_colored(imgui.ImVec4(0.58, 0.80, 1.0, 1.0), "Plyunit Physics")
            imgui.same_line(SIDEBAR_WIDTH - 42.0)
            if imgui.small_button("<<##hide_sidebar"):
                self._sidebar_open = False
            imgui.text_disabled(f"{len(EXAMPLES)} scenes  |  B: toggle")
            imgui.separator()

            # Search bar
            search_w = max(80.0, SIDEBAR_WIDTH - 60.0)
            imgui.set_next_item_width(search_w)
            _, self._search = imgui.input_text_with_hint(
                "##scene_search", "Filter scenes...", self._search
            )
            imgui.same_line()
            if imgui.button("x##clear_search"):
                self._search = ""
            imgui.spacing()

            # Scrollable categorized navigation list
            footer_h = 66.0
            list_h = max(80.0, imgui.get_content_region_avail().y - footer_h)
            if imgui.begin_child("##sidebar_nav", imgui.ImVec2(0.0, list_h), 0):
                query = self._search.strip().lower()
                shown_any = False
                for cat in CATEGORIES:
                    items = [
                        m
                        for m in EXAMPLES
                        if m.category == cat and self._matches_search(m, query)
                    ]
                    if not items:
                        continue
                    shown_any = True
                    hdr_flags = imgui.TreeNodeFlags_.default_open
                    imgui.push_style_color(
                        imgui.Col_.text, imgui.ImVec4(0.68, 0.76, 0.90, 1.0)
                    )
                    expanded = imgui.collapsing_header(
                        f"{cat.upper()} ({len(items)})##cat_{cat}", hdr_flags
                    )
                    imgui.pop_style_color()
                    if expanded:
                        for meta in items:
                            is_active = meta.slug == self._current_slug
                            if is_active:
                                imgui.push_style_color(
                                    imgui.Col_.header,
                                    imgui.ImVec4(0.19, 0.43, 0.78, 0.95),
                                )
                                imgui.push_style_color(
                                    imgui.Col_.header_hovered,
                                    imgui.ImVec4(0.24, 0.49, 0.84, 1.0),
                                )
                                imgui.push_style_color(
                                    imgui.Col_.text,
                                    imgui.ImVec4(1.0, 1.0, 1.0, 1.0),
                                )
                            label = (
                                f"  {meta.number:02d}  {meta.title}##nav_{meta.slug}"
                            )
                            clicked, _ = imgui.selectable(
                                label, is_active, 0, imgui.ImVec2(0.0, 22.0)
                            )
                            if is_active:
                                imgui.pop_style_color(3)
                            if imgui.is_item_hovered():
                                imgui.set_tooltip(f"{meta.slug}\n{meta.summary}")
                            if clicked and not is_active:
                                self.open_example(meta.slug)
                        imgui.spacing()
                if not shown_any:
                    imgui.text_disabled("No matching scenes.")
            imgui.end_child()

            # Pinned footer controls
            imgui.separator()
            if imgui.button("Prev", imgui.ImVec2(58.0, 0.0)):
                self.step_example(-1, self._current_number)
            imgui.same_line()
            if imgui.button("Next", imgui.ImVec2(58.0, 0.0)):
                self.step_example(1, self._current_number)
            imgui.same_line()
            if imgui.button("Reset", imgui.ImVec2(0.0, 0.0)):
                self.reset_current()

            pause_label = "Resume (P)" if self.paused else "Pause (P)"
            if imgui.button(pause_label, imgui.ImVec2(98.0, 0.0)):
                self.set_paused(not self.paused)
            imgui.same_line()
            if imgui.button("Step", imgui.ImVec2(58.0, 0.0)):
                self.request_single_step()
            imgui.same_line()
            if imgui.button("Defaults", imgui.ImVec2(0.0, 0.0)):
                self.reset_defaults()

        imgui.end()
        imgui.pop_style_var()


def run_physics_examples(initial_slug: str | None = None) -> None:
    """Launch physics examples with the persistent ImGui left sidebar."""
    slug = EXAMPLES[0].slug if initial_slug is None else by_slug(initial_slug).slug
    app = pu.init(
        PhysicsSuiteApp(initial_slug=slug),
        default_app_config(
            title="Plyunit Physics Examples",
            window_width=int(WORLD_WIDTH),
            window_height=int(WORLD_HEIGHT),
            physics=pu.PhysicsConfig(gravity=(0.0, 900.0)),
            imgui=pu.ImGuiConfig(enabled=True, dark_style=True, no_ini=True),
        ),
    )
    app.run()
