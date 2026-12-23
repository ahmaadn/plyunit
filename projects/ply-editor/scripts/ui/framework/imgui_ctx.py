"""Safe ``try/finally`` context managers for ImGui ``begin*``/``end*`` pairs."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from imgui_bundle import imgui

__all__ = (
    "child",
    "combo",
    "popup",
    "popup_modal",
    "tab_item",
    "window",
)


@contextmanager
def window(
    name: str,
    p_open: bool | None = None,
    flags: int = 0,
) -> Generator[tuple[bool, bool | None]]:
    """Pair ``imgui.begin`` with ``imgui.end`` unconditionally in ``finally``."""
    expanded, is_open = imgui.begin(name, p_open, flags)
    try:
        yield expanded, is_open
    finally:
        imgui.end()


@contextmanager
def child(
    child_id: str,
    size: imgui.ImVec2 | None = None,
    child_flags: int = 0,
    window_flags: int = 0,
) -> Generator[bool]:
    """Pair ``imgui.begin_child`` with ``imgui.end_child`` unconditionally."""
    visible = imgui.begin_child(
        child_id,
        size if size is not None else imgui.ImVec2(0.0, 0.0),
        child_flags,
        window_flags,
    )
    try:
        yield visible
    finally:
        imgui.end_child()


@contextmanager
def popup(popup_id: str, flags: int = 0) -> Generator[bool]:
    """Pair ``imgui.begin_popup`` with ``imgui.end_popup`` when opened."""
    opened = imgui.begin_popup(popup_id, flags)
    try:
        yield opened
    finally:
        if opened:
            imgui.end_popup()


@contextmanager
def popup_modal(
    title: str,
    p_open: bool | None = None,
    flags: int = 0,
) -> Generator[tuple[bool, bool | None]]:
    """Pair ``imgui.begin_popup_modal`` with ``imgui.end_popup`` when opened."""
    opened, visible = imgui.begin_popup_modal(title, p_open, flags)
    try:
        yield opened, visible
    finally:
        if opened:
            imgui.end_popup()


@contextmanager
def tab_item(
    label: str,
    p_open: bool | None = None,
    flags: int = 0,
) -> Generator[tuple[bool, bool | None]]:
    """Pair ``imgui.begin_tab_item`` with ``imgui.end_tab_item`` when opened."""
    opened, still_open = imgui.begin_tab_item(label, p_open, flags)
    try:
        yield opened, still_open
    finally:
        if opened:
            imgui.end_tab_item()


@contextmanager
def combo(
    label: str,
    preview_value: str,
    flags: int = 0,
) -> Generator[bool]:
    """Pair ``imgui.begin_combo`` with ``imgui.end_combo`` when opened."""
    opened = imgui.begin_combo(label, preview_value, flags)
    try:
        yield opened
    finally:
        if opened:
            imgui.end_combo()
