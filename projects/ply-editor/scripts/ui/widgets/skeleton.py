"""Animated shimmer skeleton placeholders and panel loading overlays."""

from __future__ import annotations

import math
import time
from typing import Final

from imgui_bundle import imgui

from scripts.ui.framework import theme

__all__ = (
    "draw_panel_loading_overlay",
    "loading_progress_bar",
    "shimmer_wave",
    "skeleton_list_rows",
    "skeleton_tree_rows",
)

# Deterministic (indent_level, is_folder, width_fraction) mirroring a project tree.
_TREE_PATTERN: Final[tuple[tuple[int, bool, float], ...]] = (
    (0, True, 0.34),
    (1, True, 0.42),
    (2, False, 0.68),
    (2, False, 0.54),
    (1, False, 0.61),
    (0, True, 0.38),
    (1, False, 0.72),
    (1, False, 0.48),
    (0, True, 0.30),
    (1, True, 0.46),
    (2, False, 0.64),
    (2, False, 0.52),
    (0, False, 0.58),
    (0, False, 0.44),
    (0, False, 0.66),
    (0, False, 0.49),
)

_LIST_WIDTHS: Final[tuple[float, ...]] = (
    0.66,
    0.48,
    0.74,
    0.55,
    0.61,
    0.42,
    0.70,
    0.52,
    0.64,
    0.45,
    0.72,
    0.57,
    0.60,
    0.46,
)

_SHIMMER_SPEED: Final[float] = 3.2
_SHIMMER_STEP: Final[float] = 0.42


def shimmer_wave(phase_offset: float = 0.0) -> float:
    """Return a smooth ``[0.0, 1.0]`` pulse driven by monotonic clock time."""
    return 0.5 + 0.5 * math.sin(time.monotonic() * _SHIMMER_SPEED - phase_offset)


def _blend_u32(col_a: imgui.ImVec4, col_b: imgui.ImVec4, t: float) -> int:
    clamped = max(0.0, min(1.0, t))
    return imgui.get_color_u32(
        imgui.ImVec4(
            col_a.x + (col_b.x - col_a.x) * clamped,
            col_a.y + (col_b.y - col_a.y) * clamped,
            col_a.z + (col_b.z - col_a.z) * clamped,
            col_a.w + (col_b.w - col_a.w) * clamped,
        )
    )


def _skeleton_shimmer_color(row_index: int) -> int:
    style = imgui.get_style()
    base = style.color_(imgui.Col_.header)
    peak = style.color_(imgui.Col_.header_hovered)
    t = shimmer_wave(row_index * _SHIMMER_STEP)
    return _blend_u32(base, peak, t)


def _skeleton_icon_color(row_index: int) -> int:
    style = imgui.get_style()
    base = style.color_(imgui.Col_.header_hovered)
    peak = style.color_(imgui.Col_.separator)
    t = shimmer_wave(row_index * _SHIMMER_STEP + 0.2)
    return _blend_u32(base, peak, t)


def skeleton_tree_rows(row_count: int = 16) -> None:
    """Draw animated shimmer placeholder rows resembling an Explorer file tree."""
    style = imgui.get_style()
    draw_list = imgui.get_window_draw_list()
    avail = imgui.get_content_region_avail()
    if avail.x <= 8.0 or avail.y <= 8.0:
        return

    line_h = imgui.get_text_line_height()
    row_h = line_h + style.frame_padding.y * 1.5
    bar_h = max(8.0, line_h * 0.62)
    icon_sz = max(10.0, line_h * 0.72)
    indent_w = max(12.0, style.indent_spacing * 0.72)
    rounding = max(2.0, style.frame_rounding * 0.75)

    start_pos = imgui.get_cursor_screen_pos()
    max_rows = max(1, min(row_count, int(avail.y // max(1.0, row_h))))
    for idx in range(max_rows):
        depth, is_folder, frac = _TREE_PATTERN[idx % len(_TREE_PATTERN)]
        row_y = start_pos.y + idx * row_h
        x = start_pos.x + 6.0 + depth * indent_w

        if is_folder:
            chevron_y = row_y + (row_h - 6.0) * 0.5
            draw_list.add_rect_filled(
                imgui.ImVec2(x, chevron_y),
                imgui.ImVec2(x + 5.0, chevron_y + 6.0),
                _skeleton_icon_color(idx),
                1.5,
            )
            x += 10.0
        else:
            x += 10.0

        icon_y = row_y + (row_h - icon_sz) * 0.5
        draw_list.add_rect_filled(
            imgui.ImVec2(x, icon_y),
            imgui.ImVec2(x + icon_sz, icon_y + icon_sz),
            _skeleton_icon_color(idx),
            2.0,
        )
        x += icon_sz + 7.0

        max_bar_w = max(0.0, (start_pos.x + avail.x - 10.0) - x)
        bar_w = max(24.0, min(max_bar_w, avail.x * frac))
        if max_bar_w >= 24.0:
            bar_y = row_y + (row_h - bar_h) * 0.5
            draw_list.add_rect_filled(
                imgui.ImVec2(x, bar_y),
                imgui.ImVec2(x + bar_w, bar_y + bar_h),
                _skeleton_shimmer_color(idx),
                rounding,
            )

    imgui.dummy(imgui.ImVec2(avail.x, max_rows * row_h))


def skeleton_list_rows(row_count: int = 14) -> None:
    """Draw animated shimmer placeholder rows for flat lists like Asset Browser."""
    style = imgui.get_style()
    draw_list = imgui.get_window_draw_list()
    avail = imgui.get_content_region_avail()
    if avail.x <= 8.0 or avail.y <= 8.0:
        return

    line_h = imgui.get_text_line_height()
    row_h = line_h + style.frame_padding.y * 1.6
    bar_h = max(8.0, line_h * 0.62)
    icon_sz = max(12.0, line_h * 0.78)
    rounding = max(2.0, style.frame_rounding * 0.75)

    start_pos = imgui.get_cursor_screen_pos()
    max_rows = max(1, min(row_count, int(avail.y // max(1.0, row_h))))
    for idx in range(max_rows):
        frac = _LIST_WIDTHS[idx % len(_LIST_WIDTHS)]
        row_y = start_pos.y + idx * row_h
        x = start_pos.x + 6.0

        icon_y = row_y + (row_h - icon_sz) * 0.5
        draw_list.add_rect_filled(
            imgui.ImVec2(x, icon_y),
            imgui.ImVec2(x + icon_sz, icon_y + icon_sz),
            _skeleton_icon_color(idx),
            2.0,
        )
        x += icon_sz + 8.0

        max_bar_w = max(0.0, (start_pos.x + avail.x - 10.0) - x)
        bar_w = max(24.0, min(max_bar_w, avail.x * frac))
        if max_bar_w >= 24.0:
            bar_y = row_y + (row_h - bar_h) * 0.5
            draw_list.add_rect_filled(
                imgui.ImVec2(x, bar_y),
                imgui.ImVec2(x + bar_w, bar_y + bar_h),
                _skeleton_shimmer_color(idx),
                rounding,
            )

    imgui.dummy(imgui.ImVec2(avail.x, max_rows * row_h))


def loading_progress_bar(
    fraction: float,
    *,
    width: float = 120.0,
    height: float = 4.0,
) -> None:
    """Draw a compact rounded progress bar (``fraction < 0`` for indeterminate)."""
    w = max(24.0, width)
    h = max(3.0, height)
    pos = imgui.get_cursor_screen_pos()
    draw_list = imgui.get_window_draw_list()
    track_col = imgui.get_color_u32(imgui.Col_.header)
    fill_col = imgui.get_color_u32(imgui.Col_.check_mark)
    radius = h * 0.5

    draw_list.add_rect_filled(
        pos,
        imgui.ImVec2(pos.x + w, pos.y + h),
        track_col,
        radius,
    )
    if fraction < 0.0:
        seg_w = max(12.0, w * 0.32)
        travel = w - seg_w
        t = 0.5 + 0.5 * math.sin(time.monotonic() * 2.8)
        sx = pos.x + travel * t
        draw_list.add_rect_filled(
            imgui.ImVec2(sx, pos.y),
            imgui.ImVec2(sx + seg_w, pos.y + h),
            fill_col,
            radius,
        )
    else:
        clamped = max(0.0, min(1.0, fraction))
        fill_w = w * clamped
        if fill_w > 0.5:
            draw_list.add_rect_filled(
                pos,
                imgui.ImVec2(pos.x + max(h, fill_w), pos.y + h),
                fill_col,
                radius,
            )
    imgui.dummy(imgui.ImVec2(w, h))


def draw_panel_loading_overlay(
    overlay_id: str,
    *,
    pos: tuple[float, float],
    size: tuple[float, float],
    label: str,
    detail: str = "",
    progress: float | None = None,
) -> None:
    """Draw a translucent input-blocking loading scrim over a screen rect."""
    w, h = size
    if w <= 4.0 or h <= 4.0:
        return

    style = imgui.get_style()
    bg = style.color_(imgui.Col_.window_bg)
    scrim = imgui.ImVec4(bg.x, bg.y, bg.z, 0.72)

    imgui.set_next_window_pos(imgui.ImVec2(pos[0], pos[1]), imgui.Cond_.always)
    imgui.set_next_window_size(imgui.ImVec2(w, h), imgui.Cond_.always)
    flags = int(
        imgui.WindowFlags_.no_decoration
        | imgui.WindowFlags_.no_move
        | imgui.WindowFlags_.no_scrollbar
        | imgui.WindowFlags_.no_scroll_with_mouse
        | imgui.WindowFlags_.no_saved_settings
        | imgui.WindowFlags_.no_focus_on_appearing
        | imgui.WindowFlags_.no_nav
    )
    with (
        theme.style_color(window_bg=scrim),
        theme.style_var(
            window_padding=imgui.ImVec2(0.0, 0.0),
            window_border_size=0.0,
        ),
    ):
        opened, _ = imgui.begin(overlay_id, None, flags)
        try:
            if not opened:
                return
            # Full-area invisible button absorbs pointer clicks over the overlaid panel.
            imgui.set_cursor_pos(imgui.ImVec2(0.0, 0.0))
            imgui.invisible_button(f"{overlay_id}_block", imgui.ImVec2(w, h))

            label_sz = imgui.calc_text_size(label)
            detail_sz = (
                imgui.calc_text_size(detail) if detail else imgui.ImVec2(0.0, 0.0)
            )
            bar_w = min(180.0, max(48.0, w - 32.0))
            total_h = label_sz.y
            if detail:
                total_h += 4.0 + detail_sz.y
            if progress is not None:
                total_h += 8.0 + 4.0

            cur_y = max(4.0, (h - total_h) * 0.5)
            imgui.set_cursor_pos(imgui.ImVec2(max(4.0, (w - label_sz.x) * 0.5), cur_y))
            imgui.text_unformatted(label)
            cur_y += label_sz.y

            if detail:
                cur_y += 4.0
                imgui.set_cursor_pos(
                    imgui.ImVec2(max(4.0, (w - detail_sz.x) * 0.5), cur_y)
                )
                imgui.text_disabled(detail)
                cur_y += detail_sz.y

            if progress is not None:
                cur_y += 8.0
                imgui.set_cursor_pos(imgui.ImVec2(max(4.0, (w - bar_w) * 0.5), cur_y))
                loading_progress_bar(progress, width=bar_w, height=4.0)
        finally:
            imgui.end()
