"""Reusable button and alignment widgets."""

from __future__ import annotations

from contextlib import nullcontext

from imgui_bundle import imgui

from scripts.ui import icons, theme
from scripts.ui.text_utils import set_tooltip


def button_width(label: str) -> float:
    """Return the rendered width of a button with ``label``."""
    return float(
        imgui.calc_text_size(label).x + imgui.get_style().frame_padding.x * 2.0
    )


def icon_button_width(icon: str, text: str = "") -> float:
    """Return the rendered width of an icon button."""
    return button_width(icons.with_icon(icon, text))


def align_right(item_width: float, *, same_line: bool = False) -> None:
    """Move the cursor so the next item of ``item_width`` sits at the right edge."""
    if same_line:
        imgui.same_line()
    avail = imgui.get_content_region_avail().x
    right_x = imgui.get_cursor_pos_x() + avail - item_width
    imgui.set_cursor_pos_x(max(imgui.get_cursor_pos_x(), right_x))


def button(
    label: str,
    *,
    size: imgui.ImVec2 | None = None,
    tooltip: str | None = None,
    small: bool = False,
    transparent: bool = False,
) -> bool:
    """Draw a button with optional size, small/transparent style, and tooltip."""
    ctx = theme.transparent_button() if transparent else nullcontext()
    with ctx:
        if small:
            clicked = imgui.small_button(label)
        elif size is not None:
            clicked = imgui.button(label, size)
        else:
            clicked = imgui.button(label)
    if tooltip is not None:
        set_tooltip(tooltip)
    return clicked


def icon_button(
    icon: str,
    *,
    text: str = "",
    id_suffix: str = "",
    size: imgui.ImVec2 | None = None,
    tooltip: str | None = None,
    transparent: bool = True,
) -> bool:
    """Draw an icon button, optionally borderless and transparent."""
    label = icons.with_icon(icon, text)
    full_label = f"{label}##{id_suffix}" if id_suffix else label
    return button(full_label, size=size, tooltip=tooltip, transparent=transparent)


def toggle_icon_button(
    active: bool,
    *,
    icon_active: str,
    icon_inactive: str,
    label_active: str = "",
    label_inactive: str = "",
    id_suffix: str = "",
    tooltip_active: str | None = None,
    tooltip_inactive: str | None = None,
    transparent: bool = True,
) -> bool:
    """Draw a two-state icon button that switches icon/label based on ``active``."""
    icon = icon_active if active else icon_inactive
    text = label_active if active else label_inactive
    tooltip = tooltip_active if active else tooltip_inactive
    return icon_button(
        icon,
        text=text,
        id_suffix=id_suffix,
        tooltip=tooltip,
        transparent=transparent,
    )


def _theme_label(is_dark: bool, *, show_label: bool) -> tuple[str, str]:
    icon = icons.MOON if is_dark else icons.SUN
    text = ("Dark" if is_dark else "Light") if show_label else ""
    return icon, text


def theme_toggle_width(*, is_dark: bool, show_label: bool = False) -> float:
    """Return the rendered width of :func:`theme_toggle`."""
    icon, text = _theme_label(is_dark, show_label=show_label)
    return icon_button_width(icon, text)


def theme_toggle(
    *,
    is_dark: bool,
    id_suffix: str = "theme_toggle",
    show_label: bool = False,
    transparent: bool = True,
) -> bool:
    """Draw a dark/light theme toggle button; returns True when clicked."""
    return toggle_icon_button(
        is_dark,
        icon_active=icons.MOON,
        icon_inactive=icons.SUN,
        label_active="Dark" if show_label else "",
        label_inactive="Light" if show_label else "",
        id_suffix=id_suffix,
        tooltip_active="Switch to Light Theme",
        tooltip_inactive="Switch to Dark Theme",
        transparent=transparent,
    )


__all__ = [
    "align_right",
    "button",
    "button_width",
    "icon_button",
    "icon_button_width",
    "theme_toggle",
    "theme_toggle_width",
    "toggle_icon_button",
]
