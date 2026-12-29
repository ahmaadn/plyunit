from __future__ import annotations

import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

EDITOR_ROOT = Path(__file__).resolve().parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from imgui_bundle import imgui  # noqa: E402

from scripts.ui.framework.layout import (  # noqa: E402
    SPLITTER_HIGHLIGHT_THICKNESS,
    SPLITTER_THICKNESS,
    DockLayout,
    Rect,
    draw_horizontal_splitter,
)


@contextmanager
def _imgui_frame_context() -> Generator[imgui.IO]:
    ctx = imgui.create_context()
    try:
        io = imgui.get_io()
        io.display_size = imgui.ImVec2(1280, 720)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
        io.fonts.add_font_default()
        yield io
    finally:
        imgui.destroy_context(ctx)


def _rect_bounds_from_draw_data() -> list[tuple[float, float, float, float]]:
    draw_data = imgui.get_draw_data()
    quads: list[tuple[float, float, float, float]] = []
    for cmd_list in draw_data.cmd_lists:
        verts = list(cmd_list.vtx_buffer)
        for idx in range(0, len(verts) - 3, 4):
            xs = [verts[idx + j].pos.x for j in range(4)]
            ys = [verts[idx + j].pos.y for j in range(4)]
            quads.append((min(xs), min(ys), max(xs), max(ys)))
    return quads


def test_vertical_splitter_draws_thin_centered_highlight_when_hovered() -> None:
    assert SPLITTER_THICKNESS == 6.0
    assert SPLITTER_HIGHLIGHT_THICKNESS == 2.0

    with _imgui_frame_context() as io:
        layout = DockLayout()
        left = Rect(0.0, 0.0, 300.0, 690.0)
        right = Rect(940.0, 0.0, 340.0, 690.0)

        for _ in range(2):
            io.add_mouse_pos_event(303.0, 100.0)
            imgui.new_frame()
            layout.draw_splitter("left", left, is_left=True)
            imgui.end_frame()
            imgui.render()

        quads = _rect_bounds_from_draw_data()
        assert any(
            abs((max_x - min_x) - SPLITTER_HIGHLIGHT_THICKNESS) < 0.01
            and abs(min_x - 302.0) < 0.01
            and abs(max_x - 304.0) < 0.01
            and abs(min_y - 0.0) < 0.01
            and abs(max_y - 690.0) < 0.01
            for min_x, min_y, max_x, max_y in quads
        )

        for _ in range(2):
            io.add_mouse_pos_event(937.0, 100.0)
            imgui.new_frame()
            layout.draw_splitter("right", right, is_left=False)
            imgui.end_frame()
            imgui.render()

        quads = _rect_bounds_from_draw_data()
        assert any(
            abs((max_x - min_x) - SPLITTER_HIGHLIGHT_THICKNESS) < 0.01
            and abs(min_x - 936.0) < 0.01
            and abs(max_x - 938.0) < 0.01
            for min_x, _min_y, max_x, _max_y in quads
        )


def test_bottom_splitter_draws_thin_centered_highlight_when_hovered() -> None:
    with _imgui_frame_context() as io:
        layout = DockLayout()
        bottom = Rect(300.0, 460.0, 640.0, 230.0)

        for _ in range(2):
            io.add_mouse_pos_event(500.0, 460.0)
            imgui.new_frame()
            layout.draw_bottom_splitter("bottom", bottom, avail_height=656.0)
            imgui.end_frame()
            imgui.render()

        quads = _rect_bounds_from_draw_data()
        assert any(
            abs((max_y - min_y) - SPLITTER_HIGHLIGHT_THICKNESS) < 0.01
            and abs(min_y - 459.0) < 0.01
            and abs(max_y - 461.0) < 0.01
            and abs(min_x - 300.0) < 0.01
            and abs(max_x - 940.0) < 0.01
            for min_x, min_y, max_x, max_y in quads
        )


def test_horizontal_splitter_idle_1px_and_hovered_2px() -> None:
    with _imgui_frame_context() as io:
        io.add_mouse_pos_event(1000.0, 600.0)
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0.0, 0.0))
        imgui.set_next_window_size(imgui.ImVec2(300.0, 400.0))
        imgui.begin("##test_hsplit")
        ratio = draw_horizontal_splitter("sec", 0.5, height=400.0)
        imgui.end()
        imgui.end_frame()
        imgui.render()

        assert ratio == 0.5
        idle_quads = _rect_bounds_from_draw_data()
        assert any(
            abs((max_y - min_y) - 1.0) < 0.01 for _, min_y, _, max_y in idle_quads
        )

        for _ in range(2):
            io.add_mouse_pos_event(50.0, 30.0)
            imgui.new_frame()
            imgui.set_next_window_pos(imgui.ImVec2(0.0, 0.0))
            imgui.set_next_window_size(imgui.ImVec2(300.0, 400.0))
            imgui.begin("##test_hsplit")
            draw_horizontal_splitter("sec", 0.5, height=400.0)
            imgui.end()
            imgui.end_frame()
            imgui.render()

        hover_quads = _rect_bounds_from_draw_data()
        assert any(
            abs((max_y - min_y) - SPLITTER_HIGHLIGHT_THICKNESS) < 0.01
            for _, min_y, _, max_y in hover_quads
        )
