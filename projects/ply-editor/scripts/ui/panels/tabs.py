"""Document tab bar panel."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from imgui_bundle import imgui

from scripts.core.models.tab_actions import TabAction, TabActionKind
from scripts.ui import widgets
from scripts.ui.framework import icons, imgui_ctx
from scripts.ui.framework.text_utils import elide_text, set_tooltip
from scripts.ui.panels.base import Panel

if TYPE_CHECKING:
    from scripts.core.models.document import Document

__all__ = ("TabAction", "TabActionKind", "TabBar")

logger = logging.getLogger(__name__)

TAB_LABEL_MAX_EM = 12.0


class TabBar(Panel):
    """Draws the tab bar and collects user actions."""

    def draw(self) -> list[TabAction]:
        actions: list[TabAction] = []
        if self.ctx.workspace.is_empty:
            return actions

        flags = int(
            imgui.TabBarFlags_.auto_select_new_tabs
            | imgui.TabBarFlags_.fitting_policy_scroll
            | imgui.TabBarFlags_.tab_list_popup_button
            | imgui.TabBarFlags_.no_close_with_middle_mouse_button
        )

        forced_tab = self.ctx.workspace.consume_forced_tab()
        with widgets.tab_bar("##map_tabs", flags) as opened:
            if not opened:
                return actions
            suffixes = self.ctx.workspace.unique_suffixes()
            for index, tab in enumerate(list(self.ctx.workspace.tabs)):
                self._draw_tab(
                    index,
                    tab,
                    suffixes.get(index, ""),
                    actions,
                    force_select=(forced_tab == index),
                )
        return actions

    def _draw_tab(
        self,
        index: int,
        doc: Document,
        suffix: str,
        actions: list[TabAction],
        *,
        force_select: bool = False,
    ) -> None:
        item_flags = int(imgui.TabItemFlags_.none)
        if force_select:
            item_flags |= int(imgui.TabItemFlags_.set_selected)
        if doc.dirty:
            item_flags |= int(imgui.TabItemFlags_.unsaved_document)

        full_text = icons.with_icon(
            icons.icon_for_document_kind(doc.kind), doc.label(unique_suffix=suffix)
        )
        max_width = imgui.get_font_size() * TAB_LABEL_MAX_EM
        shown_text = elide_text(full_text, max_width)
        label = f"{shown_text}###tab{id(doc)}"

        with imgui_ctx.tab_item(label, True, item_flags) as (opened, still_open):
            set_tooltip(
                doc.tooltip
                if shown_text == full_text
                else f"{full_text}\n{doc.tooltip}"
            )
            self._draw_context_menu(index, actions)
            if opened and index != self.ctx.workspace.active_index:
                actions.append(TabAction(TabActionKind.ACTIVATE, index))

        if not still_open:
            actions.append(TabAction(TabActionKind.CLOSE, index))

    def _draw_context_menu(self, index: int, actions: list[TabAction]) -> None:
        with widgets.context_menu(f"##tabctx{index}") as opened:
            if not opened:
                return
            if widgets.menu_item("Save", shortcut="Ctrl+S", icon_slot=False):
                actions.append(TabAction(TabActionKind.SAVE, index))
            imgui.separator()
            if widgets.menu_item("Close", shortcut="Ctrl+W", icon_slot=False):
                actions.append(TabAction(TabActionKind.CLOSE, index))
            if widgets.menu_item("Close Others", icon_slot=False):
                actions.append(TabAction(TabActionKind.CLOSE_OTHERS, index))
            if widgets.menu_item("Close All", icon_slot=False):
                actions.append(TabAction(TabActionKind.CLOSE_ALL, index))
