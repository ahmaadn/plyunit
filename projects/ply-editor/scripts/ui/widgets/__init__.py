"""Reusable ImGui components built on top of the editor theme."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .buttons import (
        align_right as align_right,
        button as button,
        button_width as button_width,
        icon_button as icon_button,
        icon_button_width as icon_button_width,
        theme_toggle as theme_toggle,
        theme_toggle_width as theme_toggle_width,
        toggle_icon_button as toggle_icon_button,
    )
    from .containers import (
        bordered_child as bordered_child,
        form_error_row as form_error_row,
        form_row as form_row,
        form_table as form_table,
        tab_bar as tab_bar,
        tab_item as tab_item,
        table as table,
        viewport_window as viewport_window,
        vspace as vspace,
    )
    from .inputs import (
        InlineRename as InlineRename,
        search_input as search_input,
    )
    from .menus import (
        context_menu as context_menu,
        main_menu_bar as main_menu_bar,
        menu as menu,
        menu_item as menu_item,
        menu_toggle as menu_toggle,
    )
    from .modals import ConfirmModal as ConfirmModal
    from .skeleton import (
        draw_panel_loading_overlay as draw_panel_loading_overlay,
        loading_progress_bar as loading_progress_bar,
        shimmer_wave as shimmer_wave,
        skeleton_list_rows as skeleton_list_rows,
        skeleton_tree_rows as skeleton_tree_rows,
    )
    from .text import (
        disabled_text as disabled_text,
        error_text as error_text,
        status_banner as status_banner,
    )
    from .tree import (
        draw_rounded_item_bg as draw_rounded_item_bg,
        rounded_tree_node as rounded_tree_node,
    )

__all__ = (
    "ConfirmModal",
    "InlineRename",
    "align_right",
    "bordered_child",
    "button",
    "button_width",
    "context_menu",
    "disabled_text",
    "draw_panel_loading_overlay",
    "draw_rounded_item_bg",
    "error_text",
    "form_error_row",
    "form_row",
    "form_table",
    "icon_button",
    "icon_button_width",
    "loading_progress_bar",
    "main_menu_bar",
    "menu",
    "menu_item",
    "menu_toggle",
    "rounded_tree_node",
    "search_input",
    "shimmer_wave",
    "skeleton_list_rows",
    "skeleton_tree_rows",
    "status_banner",
    "tab_bar",
    "tab_item",
    "table",
    "theme_toggle",
    "theme_toggle_width",
    "toggle_icon_button",
    "viewport_window",
    "vspace",
)

_LAZY_EXPORTS: dict[str, str] = {
    "align_right": f"{__name__}.buttons",
    "button": f"{__name__}.buttons",
    "button_width": f"{__name__}.buttons",
    "icon_button": f"{__name__}.buttons",
    "icon_button_width": f"{__name__}.buttons",
    "theme_toggle": f"{__name__}.buttons",
    "theme_toggle_width": f"{__name__}.buttons",
    "toggle_icon_button": f"{__name__}.buttons",
    "bordered_child": f"{__name__}.containers",
    "form_error_row": f"{__name__}.containers",
    "form_row": f"{__name__}.containers",
    "form_table": f"{__name__}.containers",
    "tab_bar": f"{__name__}.containers",
    "tab_item": f"{__name__}.containers",
    "table": f"{__name__}.containers",
    "viewport_window": f"{__name__}.containers",
    "vspace": f"{__name__}.containers",
    "InlineRename": f"{__name__}.inputs",
    "search_input": f"{__name__}.inputs",
    "context_menu": f"{__name__}.menus",
    "main_menu_bar": f"{__name__}.menus",
    "menu": f"{__name__}.menus",
    "menu_item": f"{__name__}.menus",
    "menu_toggle": f"{__name__}.menus",
    "ConfirmModal": f"{__name__}.modals",
    "draw_panel_loading_overlay": f"{__name__}.skeleton",
    "loading_progress_bar": f"{__name__}.skeleton",
    "shimmer_wave": f"{__name__}.skeleton",
    "skeleton_list_rows": f"{__name__}.skeleton",
    "skeleton_tree_rows": f"{__name__}.skeleton",
    "disabled_text": f"{__name__}.text",
    "error_text": f"{__name__}.text",
    "status_banner": f"{__name__}.text",
    "draw_rounded_item_bg": f"{__name__}.tree",
    "rounded_tree_node": f"{__name__}.tree",
}


def __getattr__(name: str) -> Any:
    module_name = _LAZY_EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(importlib.import_module(module_name), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted((*globals(), *__all__))
