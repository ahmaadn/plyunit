"""Shared ImGui style presets, semantic colors, and super context managers."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from typing import Any, Final, TypedDict, Unpack

from imgui_bundle import imgui

from scripts import constants as const

__all__ = (
    "TRANSPARENT",
    "ColorValue",
    "ItemFlagParams",
    "StyleColorParams",
    "StyleVarParams",
    "apply_theme",
    "disabled",
    "error_color",
    "error_text",
    "font",
    "id_scope",
    "is_dark_theme",
    "item_flag",
    "item_width",
    "muted_text",
    "style_color",
    "style_var",
    "text_wrap",
    "transparent_button",
    "transparent_headers",
)


ColorValue = imgui.ImVec4 | int

TRANSPARENT: Final = imgui.ImVec4(0.0, 0.0, 0.0, 0.0)

_PALETTE_COLOR_MAP: Final[tuple[tuple[imgui.Col_, str], ...]] = (
    (imgui.Col_.window_bg, "bg"),
    (imgui.Col_.child_bg, "surface"),
    (imgui.Col_.popup_bg, "surface"),
    (imgui.Col_.border, "border"),
    (imgui.Col_.menu_bar_bg, "bg"),
    (imgui.Col_.title_bg, "bg"),
    (imgui.Col_.title_bg_active, "surface"),
    (imgui.Col_.text, "text"),
    (imgui.Col_.text_disabled, "text_muted"),
    (imgui.Col_.frame_bg, "surface"),
    (imgui.Col_.frame_bg_hovered, "surface_hover"),
    (imgui.Col_.frame_bg_active, "surface_active"),
    (imgui.Col_.button, "surface_hover"),
    (imgui.Col_.button_hovered, "surface_active"),
    (imgui.Col_.button_active, "accent"),
    (imgui.Col_.header, "surface_hover"),
    (imgui.Col_.header_hovered, "surface_active"),
    (imgui.Col_.header_active, "accent"),
    (imgui.Col_.separator, "border"),
    (imgui.Col_.separator_hovered, "accent"),
    (imgui.Col_.separator_active, "accent_hover"),
    (imgui.Col_.scrollbar_bg, "bg"),
    (imgui.Col_.scrollbar_grab, "surface_hover"),
    (imgui.Col_.scrollbar_grab_hovered, "surface_active"),
    (imgui.Col_.scrollbar_grab_active, "accent"),
    (imgui.Col_.check_mark, "accent"),
    (imgui.Col_.slider_grab, "accent"),
    (imgui.Col_.slider_grab_active, "accent_hover"),
    (imgui.Col_.tab, "bg"),
    (imgui.Col_.tab_hovered, "surface_hover"),
    (imgui.Col_.tab_selected, "surface"),
    (imgui.Col_.tab_selected_overline, "accent"),
    (imgui.Col_.tab_dimmed, "bg"),
    (imgui.Col_.tab_dimmed_selected, "surface"),
    (imgui.Col_.table_border_light, "border"),
    (imgui.Col_.table_border_strong, "border"),
)


class StyleVarParams(TypedDict, total=False):
    """Keyword arguments matching ``imgui.StyleVar_`` attributes."""

    alpha: float
    disabled_alpha: float
    window_padding: imgui.ImVec2
    window_rounding: float
    window_border_size: float
    window_min_size: imgui.ImVec2
    window_title_align: imgui.ImVec2
    child_rounding: float
    child_border_size: float
    popup_rounding: float
    popup_border_size: float
    frame_padding: imgui.ImVec2
    frame_rounding: float
    frame_border_size: float
    item_spacing: imgui.ImVec2
    item_inner_spacing: imgui.ImVec2
    indent_spacing: float
    cell_padding: imgui.ImVec2
    scrollbar_size: float
    scrollbar_rounding: float
    scrollbar_padding: float
    grab_min_size: float
    grab_rounding: float
    image_border_size: float
    image_rounding: float
    tab_rounding: float
    tab_border_size: float
    tab_bar_border_size: float
    tab_bar_overline_size: float
    tab_min_width_base: float
    tab_min_width_shrink: float
    button_text_align: imgui.ImVec2
    selectable_rounding: float
    selectable_text_align: imgui.ImVec2
    separator_size: float
    separator_text_border_size: float
    separator_text_align: imgui.ImVec2
    separator_text_padding: imgui.ImVec2
    docking_separator_size: float
    drag_drop_target_rounding: float
    menu_item_rounding: float
    layout_align: float
    table_angled_headers_angle: float
    table_angled_headers_text_align: imgui.ImVec2
    tree_lines_size: float
    tree_lines_rounding: float


class StyleColorParams(TypedDict, total=False):
    """Keyword arguments matching ``imgui.Col_`` attributes."""

    text: ColorValue
    text_disabled: ColorValue
    text_link: ColorValue
    text_selected_bg: ColorValue
    window_bg: ColorValue
    child_bg: ColorValue
    popup_bg: ColorValue
    border: ColorValue
    border_shadow: ColorValue
    frame_bg: ColorValue
    frame_bg_hovered: ColorValue
    frame_bg_active: ColorValue
    title_bg: ColorValue
    title_bg_active: ColorValue
    title_bg_collapsed: ColorValue
    menu_bar_bg: ColorValue
    scrollbar_bg: ColorValue
    scrollbar_grab: ColorValue
    scrollbar_grab_hovered: ColorValue
    scrollbar_grab_active: ColorValue
    check_mark: ColorValue
    checkbox_selected_bg: ColorValue
    slider_grab: ColorValue
    slider_grab_active: ColorValue
    button: ColorValue
    button_hovered: ColorValue
    button_active: ColorValue
    header: ColorValue
    header_hovered: ColorValue
    header_active: ColorValue
    separator: ColorValue
    separator_hovered: ColorValue
    separator_active: ColorValue
    resize_grip: ColorValue
    resize_grip_hovered: ColorValue
    resize_grip_active: ColorValue
    input_text_cursor: ColorValue
    tab: ColorValue
    tab_hovered: ColorValue
    tab_selected: ColorValue
    tab_selected_overline: ColorValue
    tab_dimmed: ColorValue
    tab_dimmed_selected: ColorValue
    tab_dimmed_selected_overline: ColorValue
    docking_preview: ColorValue
    docking_empty_bg: ColorValue
    plot_lines: ColorValue
    plot_lines_hovered: ColorValue
    plot_histogram: ColorValue
    plot_histogram_hovered: ColorValue
    table_header_bg: ColorValue
    table_border_strong: ColorValue
    table_border_light: ColorValue
    table_row_bg: ColorValue
    table_row_bg_alt: ColorValue
    tree_lines: ColorValue
    drag_drop_target: ColorValue
    drag_drop_target_bg: ColorValue
    unsaved_marker: ColorValue
    nav_cursor: ColorValue
    nav_windowing_highlight: ColorValue
    nav_windowing_dim_bg: ColorValue
    modal_window_dim_bg: ColorValue


class ItemFlagParams(TypedDict, total=False):
    """Keyword arguments matching ``imgui.ItemFlags_`` attributes."""

    allow_duplicate_id: bool
    auto_close_popups: bool
    button_repeat: bool
    disabled: bool
    live_edit_on_input: bool
    live_edit_on_input_scalar: bool
    live_edit_on_input_text: bool
    mixed_value: bool
    no_nav: bool
    no_nav_default_focus: bool
    no_tab_stop: bool


def _build_enum_map(enum_cls: type[Any], schema: type[Any]) -> dict[str, int]:
    return {name: int(getattr(enum_cls, name)) for name in schema.__annotations__}


_STYLE_VAR_MAP: Final[dict[str, int]] = _build_enum_map(imgui.StyleVar_, StyleVarParams)
_STYLE_COLOR_MAP: Final[dict[str, int]] = _build_enum_map(imgui.Col_, StyleColorParams)
_ITEM_FLAG_MAP: Final[dict[str, int]] = _build_enum_map(
    imgui.ItemFlags_, ItemFlagParams
)


class StyleColorParams(TypedDict, total=False):
    """Keyword arguments matching ``imgui.Col_`` attributes."""

    text: ColorValue
    text_disabled: ColorValue
    text_link: ColorValue
    text_selected_bg: ColorValue
    window_bg: ColorValue
    child_bg: ColorValue
    popup_bg: ColorValue
    border: ColorValue
    border_shadow: ColorValue
    frame_bg: ColorValue
    frame_bg_hovered: ColorValue
    frame_bg_active: ColorValue
    title_bg: ColorValue
    title_bg_active: ColorValue
    title_bg_collapsed: ColorValue
    menu_bar_bg: ColorValue
    scrollbar_bg: ColorValue
    scrollbar_grab: ColorValue
    scrollbar_grab_hovered: ColorValue
    scrollbar_grab_active: ColorValue
    check_mark: ColorValue
    checkbox_selected_bg: ColorValue
    slider_grab: ColorValue
    slider_grab_active: ColorValue
    button: ColorValue
    button_hovered: ColorValue
    button_active: ColorValue
    header: ColorValue
    header_hovered: ColorValue
    header_active: ColorValue
    separator: ColorValue
    separator_hovered: ColorValue
    separator_active: ColorValue
    resize_grip: ColorValue
    resize_grip_hovered: ColorValue
    resize_grip_active: ColorValue
    input_text_cursor: ColorValue
    tab: ColorValue
    tab_hovered: ColorValue
    tab_selected: ColorValue
    tab_selected_overline: ColorValue
    tab_dimmed: ColorValue
    tab_dimmed_selected: ColorValue
    tab_dimmed_selected_overline: ColorValue
    docking_preview: ColorValue
    docking_empty_bg: ColorValue
    plot_lines: ColorValue
    plot_lines_hovered: ColorValue
    plot_histogram: ColorValue
    plot_histogram_hovered: ColorValue
    table_header_bg: ColorValue
    table_border_strong: ColorValue
    table_border_light: ColorValue
    table_row_bg: ColorValue
    table_row_bg_alt: ColorValue
    tree_lines: ColorValue
    drag_drop_target: ColorValue
    drag_drop_target_bg: ColorValue
    unsaved_marker: ColorValue
    nav_cursor: ColorValue
    nav_windowing_highlight: ColorValue
    nav_windowing_dim_bg: ColorValue
    modal_window_dim_bg: ColorValue


class ItemFlagParams(TypedDict, total=False):
    """Keyword arguments matching ``imgui.ItemFlags_`` attributes."""

    allow_duplicate_id: bool
    auto_close_popups: bool
    button_repeat: bool
    disabled: bool
    live_edit_on_input: bool
    live_edit_on_input_scalar: bool
    live_edit_on_input_text: bool
    mixed_value: bool
    no_nav: bool
    no_nav_default_focus: bool
    no_tab_stop: bool


def _build_enum_map(enum_cls: type[Any], schema: type[Any]) -> dict[str, int]:
    return {name: int(getattr(enum_cls, name)) for name in schema.__annotations__}


_STYLE_VAR_MAP: Final[dict[str, int]] = _build_enum_map(imgui.StyleVar_, StyleVarParams)
_STYLE_COLOR_MAP: Final[dict[str, int]] = _build_enum_map(imgui.Col_, StyleColorParams)
_ITEM_FLAG_MAP: Final[dict[str, int]] = _build_enum_map(
    imgui.ItemFlags_, ItemFlagParams
)


def apply_theme(dark: bool = True) -> None:
    """Apply ImGui's built-in theme, then override with editor constants."""
    if dark:
        imgui.style_colors_dark()
    else:
        imgui.style_colors_light()

    style = imgui.get_style()
    for name, val in const.THEME_STYLE_FLOATS.items():
        setattr(style, name, val)
    for name, (x, y) in const.THEME_STYLE_VEC2.items():
        setattr(style, name, imgui.ImVec2(x, y))

    palette = const.THEME_PALETTES["dark" if dark else "light"]
    for col_id, token in _PALETTE_COLOR_MAP:
        style.set_color_(col_id, imgui.ImVec4(*palette[token]))


def is_dark_theme() -> bool:
    """Return True when the active ImGui ``window_bg`` is dark."""
    bg = imgui.get_style().color_(imgui.Col_.window_bg)
    return float(bg.x + bg.y + bg.z) < 1.5


def error_color() -> imgui.ImVec4:
    """Return a high-contrast error text color for the active theme."""
    palette = const.THEME_PALETTES["dark" if is_dark_theme() else "light"]
    return imgui.ImVec4(*palette["error"])


@contextmanager
def style_var(**overrides: Unpack[StyleVarParams]) -> Generator[None]:
    """Push one or more ``imgui.StyleVar_`` overrides and pop them on exit."""
    if not overrides:
        yield
        return
    for name, value in overrides.items():
        # pyrefly: ignore [no-matching-overload]
        imgui.push_style_var(_STYLE_VAR_MAP[name], value)
    try:
        yield
    finally:
        imgui.pop_style_var(len(overrides))


@contextmanager
def style_color(**colors: Unpack[StyleColorParams]) -> Generator[None]:
    """Push one or more ``imgui.Col_`` overrides and pop them on exit."""
    if not colors:
        yield
        return
    for name, value in colors.items():
        # pyrefly: ignore [no-matching-overload]
        imgui.push_style_color(_STYLE_COLOR_MAP[name], value)
    try:
        yield
    finally:
        imgui.pop_style_color(len(colors))


@contextmanager
def item_flag(**flags: Unpack[ItemFlagParams]) -> Generator[None]:
    """Push one or more ``imgui.ItemFlags_`` overrides and pop them on exit."""
    if not flags:
        yield
        return
    for name, enabled in flags.items():
        imgui.push_item_flag(_ITEM_FLAG_MAP[name], bool(enabled))
    try:
        yield
    finally:
        for _ in flags:
            imgui.pop_item_flag()


@contextmanager
def disabled(is_disabled: bool = True) -> Generator[None]:
    """Temporarily disable ImGui items inside the block."""
    imgui.begin_disabled(is_disabled)
    try:
        yield
    finally:
        imgui.end_disabled()


@contextmanager
def text_wrap(wrap_local_pos_x: float = 0.0) -> Generator[None]:
    """Temporarily set text wrap position and restore on exit."""
    imgui.push_text_wrap_pos(wrap_local_pos_x)
    try:
        yield
    finally:
        imgui.pop_text_wrap_pos()


@contextmanager
def item_width(width: float) -> Generator[None]:
    """Temporarily push item width and restore on exit."""
    imgui.push_item_width(width)
    try:
        yield
    finally:
        imgui.pop_item_width()


@contextmanager
def id_scope(scope_id: str | int) -> Generator[None]:
    """Push ``scope_id`` onto the ImGui ID stack and pop on exit."""
    imgui.push_id(scope_id)
    try:
        yield
    finally:
        imgui.pop_id()


@contextmanager
def font(font_obj: imgui.ImFont | None, font_size: float = 0.0) -> Generator[None]:
    """Temporarily push a font/size override and pop on exit."""
    imgui.push_font(font_obj, font_size)
    try:
        yield
    finally:
        imgui.pop_font()


@contextmanager
def error_text() -> Generator[None]:
    """Temporarily style text with the theme's error color."""
    with style_color(text=error_color()):
        yield


@contextmanager
def muted_text() -> Generator[None]:
    """Temporarily style text with the theme's ``Col_.text_disabled`` color."""
    with style_color(text=imgui.get_style().color_(imgui.Col_.text_disabled)):
        yield


@contextmanager
def transparent_headers() -> Generator[None]:
    """Suppress built-in header fills when drawing a custom item background."""
    with style_color(
        header=TRANSPARENT,
        header_hovered=TRANSPARENT,
        header_active=TRANSPARENT,
    ):
        yield


@contextmanager
def transparent_button() -> Generator[None]:
    """Style a button with no border and a subtle ghost hover/active fill."""
    text = imgui.get_style().color_(imgui.Col_.text)
    hover = imgui.ImVec4(text.x, text.y, text.z, 0.08)
    active = imgui.ImVec4(text.x, text.y, text.z, 0.16)
    with (
        style_color(button=TRANSPARENT, button_hovered=hover, button_active=active),
        style_var(frame_border_size=0.0),
    ):
        yield

