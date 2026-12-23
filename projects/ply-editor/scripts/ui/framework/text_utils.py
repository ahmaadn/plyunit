"""Small ImGui text-measurement and tooltip helpers."""

from __future__ import annotations

from imgui_bundle import imgui

ELLIPSIS = "..."


def elide_text(text: str, max_width: float) -> str:
    """Shorten ``text`` with an ellipsis so it fits within ``max_width``."""
    if imgui.calc_text_size(text).x <= max_width:
        return text

    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if imgui.calc_text_size(text[:mid] + ELLIPSIS).x <= max_width:
            low = mid
        else:
            high = mid - 1
    return text[:low].rstrip() + ELLIPSIS


def text_width(text: str) -> float:
    """Measure text width with the current ImGui font (needs an active frame)."""
    return float(imgui.calc_text_size(text).x)


def set_tooltip(text: str) -> None:
    """Display a tooltip for the last item when hovered."""
    if imgui.is_item_hovered():
        imgui.set_tooltip(text)
