"""Reusable menu bar, menu, context-menu, and menu-item helpers."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from imgui_bundle import imgui

from scripts.ui.framework import icons

__all__ = ("context_menu", "main_menu_bar", "menu", "menu_item", "menu_toggle")


@contextmanager
def main_menu_bar() -> Generator[bool]:
    """Open the main menu bar and close it automatically when active."""
    opened = imgui.begin_main_menu_bar()
    try:
        yield opened
    finally:
        if opened:
            imgui.end_main_menu_bar()


@contextmanager
def menu(label: str, *, enabled: bool = True) -> Generator[bool]:
    """Open a submenu and close it automatically when active."""
    opened = imgui.begin_menu(label, enabled)
    try:
        yield opened
    finally:
        if opened:
            imgui.end_menu()


@contextmanager
def context_menu(
    popup_id: str,
    *,
    header: str | None = None,
    window: bool = False,
) -> Generator[bool]:
    """Open a right-click context menu for the last item or empty window area."""
    if window:
        flags = int(
            imgui.PopupFlags_.mouse_button_right | imgui.PopupFlags_.no_open_over_items
        )
        opened = imgui.begin_popup_context_window(popup_id, flags)
    else:
        opened = imgui.begin_popup_context_item(popup_id)
    if opened and header is not None:
        imgui.text_disabled(header)
        imgui.separator()
    try:
        yield opened
    finally:
        if opened:
            imgui.end_popup()


def menu_item(
    label: str,
    *,
    icon: str | None = None,
    shortcut: str = "",
    enabled: bool = True,
    icon_slot: bool = True,
) -> bool:
    """Draw a menu action item; returns True when clicked."""
    text = icons.with_icon(icon, label) if icon_slot else label
    clicked, _ = imgui.menu_item(text, shortcut, False, enabled)
    return clicked


def menu_toggle(
    label: str,
    selected: bool,
    *,
    icon: str | None = None,
    shortcut: str = "",
    enabled: bool = True,
    icon_slot: bool = True,
) -> tuple[bool, bool]:
    """Draw a checkable menu item; returns ``(clicked, new_selected)``."""
    text = icons.with_icon(icon, label) if icon_slot else label
    return imgui.menu_item(text, shortcut, selected, enabled)
