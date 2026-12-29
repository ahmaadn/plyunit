"""Reusable text and status banner widgets."""

from __future__ import annotations

from imgui_bundle import imgui

from scripts.ui.framework import theme

__all__ = ("disabled_text", "error_text", "status_banner")


def error_text(message: str, *, wrapped: bool = False) -> None:
    """Draw text styled with the theme's error color."""
    with theme.error_text():
        if wrapped:
            imgui.text_wrapped(message)
        else:
            imgui.text(message)


def disabled_text(message: str, *, wrapped: bool = False) -> None:
    """Draw muted/disabled text with optional word wrapping."""
    if wrapped:
        with theme.text_wrap(0.0):
            imgui.text_disabled(message)
    else:
        imgui.text_disabled(message)


def status_banner(message: str, *, dismiss_label: str = "Dismiss") -> bool:
    """Draw a dismissable status strip; returns True when dismissed."""
    if not message:
        return False
    imgui.separator()
    imgui.text_wrapped(message)
    return imgui.small_button(dismiss_label)
