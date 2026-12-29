"""Reusable container, window, tab, and form-layout components."""

from __future__ import annotations

from collections.abc import Generator, Sequence
from contextlib import contextmanager, nullcontext

from imgui_bundle import imgui

from scripts.ui.framework import theme
from scripts.ui.framework.text_utils import set_tooltip
from scripts.ui.widgets.text import error_text

__all__ = (
    "bordered_child",
    "form_error_row",
    "form_row",
    "form_table",
    "tab_bar",
    "tab_item",
    "table",
    "viewport_window",
    "vspace",
)


_VIEWPORT_WINDOW_FLAGS = int(
    imgui.WindowFlags_.no_decoration
    | imgui.WindowFlags_.no_move
    | imgui.WindowFlags_.no_bring_to_front_on_focus
)


@contextmanager
def viewport_window(
    window_id: str,
    *,
    flags: int = _VIEWPORT_WINDOW_FLAGS,
    padding: bool = True,
) -> Generator[bool]:
    """Open an undecorated window covering the full main viewport."""
    viewport = imgui.get_main_viewport()
    imgui.set_next_window_pos(viewport.work_pos)
    imgui.set_next_window_size(viewport.work_size)
    ctx = (
        nullcontext()
        if padding
        else theme.style_var(window_padding=imgui.ImVec2(0.0, 0.0))
    )
    with ctx:
        expanded, _ = imgui.begin(window_id, None, flags)
    try:
        yield expanded
    finally:
        imgui.end()


@contextmanager
def bordered_child(
    child_id: str,
    *,
    width: float = 0.0,
    height: float = 0.0,
) -> Generator[bool]:
    """Scrollable child region with borders; always calls ``end_child``."""
    visible = imgui.begin_child(
        child_id, imgui.ImVec2(width, height), int(imgui.ChildFlags_.borders)
    )
    try:
        yield visible
    finally:
        imgui.end_child()


@contextmanager
def table(
    table_id: str,
    columns: Sequence[tuple[str, float | None]],
    *,
    flags: int = 0,
) -> Generator[bool]:
    """Begin a table with fixed (``float``) or stretched (``None``) columns."""
    opened = imgui.begin_table(table_id, len(columns), flags)
    if opened:
        for col_id, width in columns:
            if width is None:
                imgui.table_setup_column(
                    col_id, int(imgui.TableColumnFlags_.width_stretch)
                )
            else:
                imgui.table_setup_column(
                    col_id, int(imgui.TableColumnFlags_.width_fixed), width
                )
    try:
        yield opened
    finally:
        if opened:
            imgui.end_table()


@contextmanager
def form_table(table_id: str, *, label_em: float = 6.0) -> Generator[bool]:
    """Two-column property form table (fixed label column, stretched control)."""
    with table(
        table_id,
        [("##label", imgui.get_font_size() * label_em), ("##value", None)],
    ) as opened:
        yield opened


@contextmanager
def form_row(label: str, *, stretch_width: bool = True) -> Generator[None]:
    """Render one labeled row inside :func:`form_table`."""
    imgui.table_next_row()
    imgui.table_next_column()
    imgui.align_text_to_frame_padding()
    imgui.text(label)
    imgui.table_next_column()
    if stretch_width:
        imgui.set_next_item_width(-1.0)
    yield


def form_error_row(message: str) -> None:
    """Render a validation error aligned under the value column."""
    imgui.table_next_row()
    imgui.table_next_column()
    imgui.table_next_column()
    error_text(message)


@contextmanager
def tab_bar(bar_id: str, flags: int = 0) -> Generator[bool]:
    """Begin a tab bar and close it automatically when opened."""
    opened = imgui.begin_tab_bar(bar_id, flags)
    try:
        yield opened
    finally:
        if opened:
            imgui.end_tab_bar()


@contextmanager
def tab_item(
    label: str, *, tooltip: str | None = None, flags: int = 0
) -> Generator[bool]:
    """Begin a tab item with optional tooltip and close it when active."""
    opened, _ = imgui.begin_tab_item(label, None, flags)
    if tooltip is not None:
        set_tooltip(tooltip)
    try:
        yield opened
    finally:
        if opened:
            imgui.end_tab_item()


def vspace(height: float) -> None:
    """Insert vertical spacing inside the current window."""
    imgui.dummy(imgui.ImVec2(0.0, height))
