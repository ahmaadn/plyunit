"""Reusable input widgets and stateful inline-rename controller."""

from __future__ import annotations

from imgui_bundle import imgui

from scripts.ui.framework import icons, theme
from scripts.ui.widgets.base import Widget
from scripts.ui.widgets.buttons import icon_button, icon_button_width

__all__ = ("InlineRename", "search_input")


def search_input(
    widget_id: str,
    value: str,
    *,
    hint: str = "Search...",
    width: float = -1.0,
    clearable: bool = True,
) -> tuple[bool, str]:
    """Draw a search input field with an optional clear button."""
    with theme.id_scope(widget_id):
        if clearable and value:
            clear_w = icon_button_width(icons.CLOSE)
            spacing = imgui.get_style().item_spacing.x
            input_w = (
                -(clear_w + spacing)
                if width < 0.0
                else max(1.0, width - clear_w - spacing)
            )
            imgui.set_next_item_width(input_w)
            changed, new_value = imgui.input_text_with_hint("##query", hint, value)
            imgui.same_line()
            if icon_button(icons.CLOSE, id_suffix="clear", tooltip="Clear"):
                return True, ""
            return changed, new_value

        imgui.set_next_item_width(width)
        return imgui.input_text_with_hint("##query", hint, value)


class InlineRename(Widget):
    """Stateful inline-rename controller with Enter/Escape and focus handling."""

    def __init__(self, widget_id: str = "inline_rename") -> None:
        super().__init__(widget_id)
        self.active_key: int | str | None = None
        self.text: str = ""
        self._focus_pending: bool = False

    def is_editing(self, key: int | str) -> bool:
        """Return True when ``key`` is currently in rename mode."""
        return self.active_key == key

    def start(self, key: int | str, initial_text: str) -> None:
        """Enter rename mode for ``key`` with ``initial_text``."""
        self.active_key = key
        self.text = initial_text
        self._focus_pending = True

    def cancel(self) -> None:
        """Exit rename mode without committing."""
        self.active_key = None
        self._focus_pending = False

    def draw_input(self, *, width: float = -1.0) -> bool:
        """Draw the inline rename input; returns True if committed via Enter."""
        with self.scoped_id():
            if self._focus_pending:
                imgui.set_keyboard_focus_here()
                self._focus_pending = False
            imgui.set_next_item_width(width)
            committed, self.text = imgui.input_text(
                "##rename_input",
                self.text,
                int(
                    imgui.InputTextFlags_.enter_returns_true
                    | imgui.InputTextFlags_.auto_select_all
                ),
            )
            return committed

    def resolve(
        self, *, committed: bool = False, cancelled: bool = False
    ) -> tuple[bool, str]:
        """Finish or continue editing; returns ``(committed, stripped_text)``."""
        if committed:
            value = self.text.strip()
            self.cancel()
            return True, value
        if cancelled or imgui.is_key_pressed(imgui.Key.escape):
            self.cancel()
        return False, ""
