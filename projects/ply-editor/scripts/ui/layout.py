"""Fixed IDE-style window layout: left sidebar, center, right sidebar.

Every panel used to be a floating ImGui window that stacked and covered
the canvas. This module installs a fixed layout instead:

* **Left sidebar** — assets & palette (tile sources).
* **Center** — map tab bar plus canvas (kept transparent so the raylib
  render behind it stays visible).
* **Right sidebar** — properties: layers, physics, objects, autotiles,
  settings.

Both sidebars can be resized with splitters. The center viewport rect
is exposed through :attr:`DockLayout.viewport` so the canvas knows
which area accepts mouse input — without it, clicks on a sidebar would
also paint tiles.
"""

from __future__ import annotations

import logging
from collections.abc import Generator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from typing import TYPE_CHECKING

from imgui_bundle import imgui

from scripts.ui import theme

if TYPE_CHECKING:
    from scripts.state.settings import UISpacingConfig

logger = logging.getLogger(__name__)


__all__ = (
    "DEFAULT_BOTTOM_HEIGHT",
    "DEFAULT_LEFT_WIDTH",
    "DEFAULT_RIGHT_WIDTH",
    "MAX_BOTTOM_FRACTION",
    "MAX_SIDEBAR_FRACTION",
    "MAX_SIDEBAR_WIDTH",
    "MIN_BOTTOM_HEIGHT",
    "MIN_SECTION_FRACTION",
    "MIN_SIDEBAR_WIDTH",
    "STATUS_BAR_HEIGHT",
    "TAB_BAR_HEIGHT",
    "DockLayout",
    "Rect",
    "clamp_split",
    "draw_horizontal_splitter",
)


MIN_SIDEBAR_WIDTH = 180.0
MAX_SIDEBAR_WIDTH = 640.0
MAX_SIDEBAR_FRACTION = 0.4
DEFAULT_LEFT_WIDTH = 300.0
DEFAULT_RIGHT_WIDTH = 340.0
DEFAULT_BOTTOM_HEIGHT = 230.0
MIN_BOTTOM_HEIGHT = 140.0
MAX_BOTTOM_FRACTION = 0.55
SPLITTER_THICKNESS = 6.0
SPLITTER_HIGHLIGHT_THICKNESS = 2.0
STATUS_BAR_HEIGHT = 30.0
TAB_BAR_HEIGHT = 34.0

MIN_SECTION_FRACTION = 0.15
"""Minimum share of one section in a vertical sidebar split.

Without this limit, dragging a divider all the way makes one browser
vanish entirely and it cannot be recovered without editing
``editor.json``.
"""


@dataclass(slots=True)
class Rect:
    """A rectangle in screen coordinates."""

    x: float
    y: float
    width: float
    height: float

    def contains(self, px: float, py: float) -> bool:
        """Return whether the point lies inside the rectangle."""
        return (
            self.x <= px <= self.x + self.width and self.y <= py <= self.y + self.height
        )


class DockLayout:
    """Computes and draws the editor's layout skeleton.

    Attributes:
        left_width: Left sidebar width in pixels.
        right_width: Right sidebar width in pixels.
        show_left: Whether the left sidebar is visible.
        show_right: Whether the right sidebar is visible.
        show_tabs: Reserve :data:`TAB_BAR_HEIGHT` above the center area
            for a tab bar (set ``False`` when there is no tab bar).
        viewport: Center canvas area after subtracting sidebars and
            bars.
    """

    def __init__(
        self,
        left_width: float = DEFAULT_LEFT_WIDTH,
        right_width: float = DEFAULT_RIGHT_WIDTH,
    ) -> None:
        """Initialize the layout with the given sidebar widths."""
        self.left_width = left_width
        self.right_width = right_width
        self.bottom_height = DEFAULT_BOTTOM_HEIGHT
        self.status_bar_height = STATUS_BAR_HEIGHT
        self.tab_bar_height = TAB_BAR_HEIGHT
        self.show_left = True
        self.show_right = True
        self.show_tabs = True
        self.show_bottom = False
        self.viewport = Rect(0.0, 0.0, 0.0, 0.0)
        self.bottom_rect = Rect(0.0, 0.0, 0.0, 0.0)

    def apply_spacing(self, spacing: UISpacingConfig) -> None:
        """Update layout chrome heights from user spacing settings."""
        self.status_bar_height = spacing.status_bar_height
        self.tab_bar_height = spacing.tab_bar_height

    @staticmethod
    def max_sidebar_width(total_width: float) -> float:
        """Return the maximum width of one sidebar for a given window width.

        This is the smaller of the absolute cap and
        :data:`MAX_SIDEBAR_FRACTION` of the window width, but never
        below :data:`MIN_SIDEBAR_WIDTH` so a sidebar stays visible in
        very narrow windows.
        """
        fraction = max(0.0, total_width) * MAX_SIDEBAR_FRACTION
        return max(MIN_SIDEBAR_WIDTH, min(MAX_SIDEBAR_WIDTH, fraction))

    def clamp_widths(self, total_width: float) -> None:
        """Keep the sidebars from consuming the whole screen.

        The clamped values are written back to :attr:`left_width` /
        :attr:`right_width` so the widths saved to ``editor.json`` are
        already valid and do not jump when the window is resized.
        """
        max_each = self.max_sidebar_width(total_width)
        self.left_width = min(max(self.left_width, MIN_SIDEBAR_WIDTH), max_each)
        self.right_width = min(max(self.right_width, MIN_SIDEBAR_WIDTH), max_each)

    def clamp_bottom_height(self, avail_height: float) -> float:
        """Clamp ``bottom_height`` within usable bounds for ``avail_height``."""
        if avail_height <= 0.0:
            self.bottom_rect = Rect(0.0, 0.0, 0.0, 0.0)
            return 0.0
        max_bottom = max(MIN_BOTTOM_HEIGHT, avail_height * MAX_BOTTOM_FRACTION)
        clamped = min(
            max(self.bottom_height, MIN_BOTTOM_HEIGHT), max_bottom, avail_height
        )
        self.bottom_height = clamped
        return clamped

    def reset_widths(self) -> None:
        """Restore both sidebars to their default widths."""
        self.left_width = DEFAULT_LEFT_WIDTH
        self.right_width = DEFAULT_RIGHT_WIDTH

    def compute(self, *, has_tabs: bool = True) -> tuple[Rect, Rect, Rect]:
        """Compute the left, center, and right rects for this frame.

        Args:
            has_tabs: Whether any document tabs are currently open.

        Returns:
            Tuple ``(left, center, right)``.
        """
        viewport = imgui.get_main_viewport()
        origin_x = viewport.work_pos.x
        origin_y = viewport.work_pos.y
        total_w = viewport.work_size.x
        total_h = viewport.work_size.y

        self.clamp_widths(total_w)
        left_w = self.left_width if self.show_left else 0.0
        right_w = self.right_width if self.show_right else 0.0

        body_y = origin_y
        body_h = max(0.0, total_h - self.status_bar_height)

        left = Rect(origin_x, body_y, left_w, body_h)
        center = Rect(
            origin_x + left_w,
            body_y,
            max(0.0, total_w - left_w - right_w),
            body_h,
        )
        right = Rect(origin_x + total_w - right_w, body_y, right_w, body_h)

        # The canvas only accepts the mouse below the tab bar (when present).
        tabs = self.tab_bar_height if (self.show_tabs and has_tabs) else 0.0
        avail_center_h = max(0.0, center.height - tabs)
        if self.show_bottom and has_tabs and avail_center_h > 0.0:
            bottom_h = self.clamp_bottom_height(avail_center_h)
            top_h = max(0.0, avail_center_h - bottom_h)
            self.viewport = Rect(center.x, center.y + tabs, center.width, top_h)
            self.bottom_rect = Rect(
                center.x, center.y + tabs + top_h, center.width, bottom_h
            )
        else:
            self.viewport = Rect(
                center.x, center.y + tabs, center.width, avail_center_h
            )
            self.bottom_rect = Rect(0.0, 0.0, 0.0, 0.0)
        return left, center, right

    def status_bar_rect(self) -> Rect:
        """Return the status-bar strip rect at the bottom of the window."""
        viewport = imgui.get_main_viewport()
        return Rect(
            viewport.work_pos.x,
            viewport.work_pos.y + viewport.work_size.y - self.status_bar_height,
            viewport.work_size.x,
            self.status_bar_height,
        )

    @staticmethod
    def begin_fixed(
        name: str, rect: Rect, *, transparent: bool = False, padding: bool = True
    ) -> bool:
        """Open an undecorated window locked to a rect.

        Args:
            name: Window ID.
            rect: Position and size.
            transparent: Skip drawing the background (used by the
                canvas viewport).
            padding: Use standard ImGui padding.

        Returns:
            True when the window's contents should be drawn.
        """
        imgui.set_next_window_pos(imgui.ImVec2(rect.x, rect.y))
        imgui.set_next_window_size(imgui.ImVec2(rect.width, rect.height))

        flags = (
            imgui.WindowFlags_.no_title_bar
            | imgui.WindowFlags_.no_resize
            | imgui.WindowFlags_.no_move
            | imgui.WindowFlags_.no_collapse
            | imgui.WindowFlags_.no_bring_to_front_on_focus
            | imgui.WindowFlags_.no_nav_focus
            | imgui.WindowFlags_.no_saved_settings
        )
        if transparent:
            flags |= imgui.WindowFlags_.no_background
        if not padding:
            flags |= (
                imgui.WindowFlags_.no_scrollbar
                | imgui.WindowFlags_.no_scroll_with_mouse
            )

        with (
            nullcontext()
            if padding
            else theme.style_var(window_padding=imgui.ImVec2(0.0, 0.0))
        ):
            expanded, _ = imgui.begin(name, None, int(flags))
        return expanded

    @contextmanager
    def fixed_window(
        self,
        name: str,
        rect: Rect,
        *,
        transparent: bool = False,
        padding: bool = True,
    ) -> Generator[bool]:
        """Context manager wrapper around :meth:`begin_fixed` / ``imgui.end``."""
        expanded = self.begin_fixed(
            name, rect, transparent=transparent, padding=padding
        )
        try:
            yield expanded
        finally:
            imgui.end()

    def draw_splitter(self, name: str, rect: Rect, *, is_left: bool) -> None:
        """Draw a draggable handle at the edge of a sidebar.

        Args:
            name: Unique splitter ID.
            rect: Sidebar rect adjacent to the splitter.
            is_left: True when the splitter is at the right edge of the
                left sidebar.
        """
        x = rect.x + rect.width if is_left else rect.x - SPLITTER_THICKNESS
        handle = Rect(x, rect.y, SPLITTER_THICKNESS, rect.height)

        imgui.set_next_window_pos(imgui.ImVec2(handle.x, handle.y))
        # Without ``window_min_size`` 0, ImGui forces this window to
        # ``style.window_min_size`` (32px), showing as a dark box at the
        # sidebar edge. ``no_background`` + border 0 hides the window;
        # only the highlight rect below is visible on hover.
        flags: imgui.WindowFlags_ = (
            imgui.WindowFlags_.no_title_bar
            | imgui.WindowFlags_.no_resize
            | imgui.WindowFlags_.no_move
            | imgui.WindowFlags_.no_scrollbar
            | imgui.WindowFlags_.no_saved_settings
            | imgui.WindowFlags_.no_bring_to_front_on_focus
        )
        imgui.set_next_window_size(imgui.ImVec2(handle.width, handle.height))
        with theme.style_var(
            window_padding=imgui.ImVec2(0.0, 0.0),
            window_min_size=imgui.ImVec2(0.0, 0.0),
            window_border_size=0.0,
        ):
            imgui.begin(f"##splitter_{name}", None, int(flags))

        imgui.invisible_button(
            f"##grip_{name}", imgui.ImVec2(handle.width, handle.height)
        )
        hovered = imgui.is_item_hovered()
        active = imgui.is_item_active()

        if hovered or active:
            imgui.set_mouse_cursor(imgui.MouseCursor_.resize_ew)
        if active:
            delta = imgui.get_io().mouse_delta.x
            if delta:
                if is_left:
                    self.left_width += delta
                else:
                    self.right_width -= delta
                # Clamp right away instead of waiting for the next
                # frame's compute(), so the grip is never seen crossing
                # the limit and bouncing back.
                self.clamp_widths(imgui.get_main_viewport().work_size.x)

        if imgui.is_item_hovered() and imgui.is_mouse_double_clicked(0):
            self.reset_widths()

        if hovered or active:
            color = imgui.get_color_u32(
                imgui.Col_.separator_active if active else imgui.Col_.separator_hovered
            )
            cx = handle.x + handle.width * 0.5
            half = SPLITTER_HIGHLIGHT_THICKNESS * 0.5
            draw_list = imgui.get_window_draw_list()
            draw_list.add_rect_filled(
                imgui.ImVec2(cx - half, handle.y),
                imgui.ImVec2(cx + half, handle.y + handle.height),
                color,
            )

        imgui.end()

    def draw_bottom_splitter(
        self, name: str, bottom_rect: Rect, *, avail_height: float
    ) -> None:
        """Draw a draggable horizontal handle at the top edge of ``bottom_rect``."""
        if bottom_rect.width <= 0.0 or bottom_rect.height <= 0.0:
            return
        handle = Rect(
            bottom_rect.x,
            bottom_rect.y - SPLITTER_THICKNESS * 0.5,
            bottom_rect.width,
            SPLITTER_THICKNESS,
        )
        imgui.set_next_window_pos(imgui.ImVec2(handle.x, handle.y))
        flags: imgui.WindowFlags_ = (
            imgui.WindowFlags_.no_title_bar
            | imgui.WindowFlags_.no_resize
            | imgui.WindowFlags_.no_move
            | imgui.WindowFlags_.no_scrollbar
            | imgui.WindowFlags_.no_saved_settings
            | imgui.WindowFlags_.no_bring_to_front_on_focus
        )
        imgui.set_next_window_size(imgui.ImVec2(handle.width, handle.height))
        with theme.style_var(
            window_padding=imgui.ImVec2(0.0, 0.0),
            window_min_size=imgui.ImVec2(0.0, 0.0),
            window_border_size=0.0,
        ):
            imgui.begin(f"##splitter_{name}", None, int(flags))

        imgui.invisible_button(
            f"##grip_{name}", imgui.ImVec2(handle.width, handle.height)
        )
        hovered = imgui.is_item_hovered()
        active = imgui.is_item_active()

        if hovered or active:
            imgui.set_mouse_cursor(imgui.MouseCursor_.resize_ns)
        if active:
            delta = imgui.get_io().mouse_delta.y
            if delta:
                self.bottom_height -= delta
                self.clamp_bottom_height(avail_height)

        if imgui.is_item_hovered() and imgui.is_mouse_double_clicked(0):
            self.bottom_height = DEFAULT_BOTTOM_HEIGHT
            self.clamp_bottom_height(avail_height)

        if hovered or active:
            color = imgui.get_color_u32(
                imgui.Col_.separator_active if active else imgui.Col_.separator_hovered
            )
            cy = handle.y + handle.height * 0.5
            half = SPLITTER_HIGHLIGHT_THICKNESS * 0.5
            draw_list = imgui.get_window_draw_list()
            draw_list.add_rect_filled(
                imgui.ImVec2(handle.x, cy - half),
                imgui.ImVec2(handle.x + handle.width, cy + half),
                color,
            )

        imgui.end()


def clamp_split(ratio: float) -> float:
    """Keep a split ratio within the usable range."""
    return min(max(ratio, MIN_SECTION_FRACTION), 1.0 - MIN_SECTION_FRACTION)


def draw_horizontal_splitter(
    name: str, ratio: float, *, height: float, thickness: float = SPLITTER_THICKNESS
) -> float:
    """Draw a draggable horizontal divider inside a panel.

    Unlike :meth:`DockLayout.draw_splitter`, which uses its own ImGui
    window in screen coordinates, this helper is drawn inline inside
    its parent layout — used to split one sidebar into two stacked
    sections.

    Args:
        name: Unique divider ID.
        ratio: Current top-section height ratio (0..1).
        height: Total height of the split area, in pixels.
        thickness: Handle thickness.

    Returns:
        The new ratio after interaction, already clamped.
    """
    imgui.invisible_button(f"##hsplit_{name}", imgui.ImVec2(-1, thickness))
    hovered = imgui.is_item_hovered()
    active = imgui.is_item_active()

    if hovered or active:
        imgui.set_mouse_cursor(imgui.MouseCursor_.resize_ns)
    if active and height > 0.0:
        delta = imgui.get_io().mouse_delta.y
        if delta:
            ratio = clamp_split(ratio + delta / height)
    if hovered and imgui.is_mouse_double_clicked(0):
        ratio = 0.5

    highlight = hovered or active
    color = imgui.get_color_u32(
        imgui.Col_.separator_active
        if active
        else (imgui.Col_.separator_hovered if hovered else imgui.Col_.separator)
    )
    rect_min = imgui.get_item_rect_min()
    rect_max = imgui.get_item_rect_max()
    cy = (rect_min.y + rect_max.y) * 0.5
    half = (SPLITTER_HIGHLIGHT_THICKNESS if highlight else 1.0) * 0.5
    imgui.get_window_draw_list().add_rect_filled(
        imgui.ImVec2(rect_min.x, cy - half),
        imgui.ImVec2(rect_max.x, cy + half),
        color,
    )
    return clamp_split(ratio)
