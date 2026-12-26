"""ImGui launcher menu scene for plyunit physics examples."""

from __future__ import annotations

from typing import TYPE_CHECKING

import raylib as rl
from imgui_bundle import imgui

import plyunit as pu
from examples.physics._registry import CATEGORIES, EXAMPLES, ExampleMeta

if TYPE_CHECKING:
    from examples.physics._app import PhysicsSuiteApp


class LauncherScene(pu.SceneUnit):
    """Full-screen ImGui menu to browse and launch every physics example."""

    def __init__(self, app_host: PhysicsSuiteApp) -> None:
        super().__init__("PhysicsLauncher", pass_name="world")
        self._app_host = app_host
        self._imgui: pu.ImGui = None  # type: ignore[assignment]
        self._tabs: tuple[str, ...] = ("all", *CATEGORIES)
        self._active_tab = "all"
        self._search = ""
        self._selected_slug = EXAMPLES[0].slug

    def on_load(self) -> None:
        self._imgui = self.one("@ImGui", scope="global")
        self._imgui.add_draw(self._draw_menu)

    def on_unload(self) -> None:
        self._imgui.remove_draw(self._draw_menu)

    def _filtered(self) -> list[ExampleMeta]:
        q = self._search.strip().lower()
        out: list[ExampleMeta] = []
        for meta in EXAMPLES:
            if self._active_tab != "all" and meta.category != self._active_tab:
                continue
            if q and not (
                q in meta.slug.lower()
                or q in meta.title.lower()
                or q in meta.category.lower()
                or q in meta.summary.lower()
            ):
                continue
            out.append(meta)
        return out

    def update(self, dt: float) -> None:
        _ = dt
        if self._imgui.want_capture_keyboard():
            return
        items = self._filtered()
        if not items:
            return
        idx = next(
            (i for i, m in enumerate(items) if m.slug == self._selected_slug),
            0,
        )
        if rl.IsKeyPressed(rl.KEY_DOWN) or rl.IsKeyPressed(rl.KEY_S):
            self._selected_slug = items[min(len(items) - 1, idx + 1)].slug
        elif rl.IsKeyPressed(rl.KEY_UP) or rl.IsKeyPressed(rl.KEY_W):
            self._selected_slug = items[max(0, idx - 1)].slug
        elif rl.IsKeyPressed(rl.KEY_ENTER):
            self._app_host.open_example(items[idx].slug)
        elif rl.IsKeyPressed(rl.KEY_ESCAPE):
            self._app_host.running = False

    def _draw_menu(self) -> None:
        io = imgui.get_io()
        margin = 20.0
        imgui.set_next_window_pos(imgui.ImVec2(margin, margin), imgui.Cond_.always)
        imgui.set_next_window_size(
            imgui.ImVec2(
                max(320.0, io.display_size.x - margin * 2.0),
                max(240.0, io.display_size.y - margin * 2.0),
            ),
            imgui.Cond_.always,
        )
        flags = (
            imgui.WindowFlags_.no_resize
            | imgui.WindowFlags_.no_move
            | imgui.WindowFlags_.no_collapse
        )
        opened, _ = imgui.begin(
            f"Plyunit Physics Examples ({len(EXAMPLES)} scenes)###PhysicsLauncher",
            None,
            flags,
        )
        if opened:
            imgui.text_colored(
                imgui.ImVec4(0.65, 0.78, 0.96, 1.0),
                "Full plyunit ecosystem: SceneUnit + NodeUnit + Physics + ImGui",
            )
            imgui.text_disabled(
                "CLI: uv run plyunit-example --physics [name] | --physics --list"
            )
            imgui.separator()

            for i, tab in enumerate(self._tabs):
                if i > 0:
                    imgui.same_line()
                is_active = self._active_tab == tab
                if is_active:
                    imgui.push_style_color(
                        imgui.Col_.button, imgui.ImVec4(0.22, 0.44, 0.76, 1.0)
                    )
                if imgui.button(tab.upper()):
                    self._active_tab = tab
                if is_active:
                    imgui.pop_style_color()

            imgui.set_next_item_width(340.0)
            _, self._search = imgui.input_text("Search", self._search)
            imgui.same_line()
            if imgui.button("Clear"):
                self._search = ""

            items = self._filtered()
            table_flags = (
                imgui.TableFlags_.borders
                | imgui.TableFlags_.row_bg
                | imgui.TableFlags_.scroll_y
                | imgui.TableFlags_.resizable
            )
            footer_h = 62.0
            avail_h = max(120.0, imgui.get_content_region_avail().y - footer_h)
            if imgui.begin_table(
                "PhysicsExamplesTable", 6, table_flags, imgui.ImVec2(0.0, avail_h)
            ):
                imgui.table_setup_column("#", imgui.TableColumnFlags_.width_fixed, 34.0)
                imgui.table_setup_column(
                    "Category", imgui.TableColumnFlags_.width_fixed, 96.0
                )
                imgui.table_setup_column(
                    "Title", imgui.TableColumnFlags_.width_fixed, 210.0
                )
                imgui.table_setup_column(
                    "Slug", imgui.TableColumnFlags_.width_fixed, 175.0
                )
                imgui.table_setup_column(
                    "Summary", imgui.TableColumnFlags_.width_stretch
                )
                imgui.table_setup_column(
                    "Launch", imgui.TableColumnFlags_.width_fixed, 72.0
                )
                imgui.table_headers_row()

                for meta in items:
                    imgui.table_next_row()
                    imgui.table_set_column_index(0)
                    is_sel = meta.slug == self._selected_slug
                    clicked, _ = imgui.selectable(
                        f"{meta.number:02d}##row_{meta.slug}",
                        is_sel,
                        imgui.SelectableFlags_.span_all_columns
                        | imgui.SelectableFlags_.allow_overlap,
                    )
                    if clicked:
                        self._selected_slug = meta.slug
                    if imgui.is_item_hovered() and imgui.is_mouse_double_clicked(0):
                        self._app_host.open_example(meta.slug)

                    imgui.table_set_column_index(1)
                    imgui.text_colored(
                        imgui.ImVec4(0.54, 0.78, 1.0, 1.0), meta.category
                    )
                    imgui.table_set_column_index(2)
                    imgui.text(meta.title)
                    imgui.table_set_column_index(3)
                    imgui.text_disabled(meta.slug)
                    imgui.table_set_column_index(4)
                    imgui.text_wrapped(meta.summary)
                    imgui.table_set_column_index(5)
                    if imgui.small_button(f"Run##run_{meta.slug}"):
                        self._app_host.open_example(meta.slug)

                imgui.end_table()

            imgui.separator()
            selected = next(
                (m for m in items if m.slug == self._selected_slug),
                items[0] if items else None,
            )
            if selected is not None:
                imgui.text(
                    f"Selected: [{selected.number:02d}] "
                    f"{selected.title} ({selected.slug})"
                )
                if imgui.button("Launch Selected"):
                    self._app_host.open_example(selected.slug)
                imgui.same_line()
            imgui.text_disabled(
                "Benchmarks: uv run python benchmarks/physics_suite_benchmark.py"
            )

        imgui.end()
