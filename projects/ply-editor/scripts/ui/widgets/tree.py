"""Reusable tree and row-background widgets."""

from __future__ import annotations

from imgui_bundle import imgui

from scripts.ui.framework import theme

__all__ = ("draw_rounded_item_bg", "rounded_tree_node")


def draw_rounded_item_bg(
    draw_list: imgui.ImDrawList,
    *,
    selected: bool = False,
    rounding: float | None = None,
) -> None:
    """Draw a rounded hover, active, or selected background for the last item."""
    active = imgui.is_item_active()
    hovered = imgui.is_item_hovered()
    if not (selected or hovered or active):
        return
    if active:
        col_id = imgui.Col_.header_active
    elif hovered:
        col_id = imgui.Col_.header_hovered
    else:
        col_id = imgui.Col_.header
    radius = imgui.get_style().selectable_rounding if rounding is None else rounding
    draw_list.add_rect_filled(
        imgui.get_item_rect_min(),
        imgui.get_item_rect_max(),
        imgui.get_color_u32(col_id),
        radius,
    )


def rounded_tree_node(
    label: str,
    flags: int = 0,
    *,
    rounding: float | None = None,
) -> bool:
    """Draw a tree node whose hover/active/selected fill uses rounded corners.

    Dear ImGui's ``tree_node_ex`` does not apply ``StyleVar_.selectable_rounding``
    to its header fill, so this helper suppresses the native fill and paints a
    rounded rect behind the label via draw-list channels.
    """
    draw_list = imgui.get_window_draw_list()
    draw_list.channels_split(2)
    draw_list.channels_set_current(1)
    with theme.transparent_headers():
        opened = imgui.tree_node_ex(label, flags)

    draw_list.channels_set_current(0)
    selected = bool(flags & int(imgui.TreeNodeFlags_.selected))
    draw_rounded_item_bg(draw_list, selected=selected, rounding=rounding)
    draw_list.channels_merge()
    return opened
