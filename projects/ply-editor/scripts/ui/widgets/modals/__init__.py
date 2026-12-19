"""Reusable modal dialog components."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from imgui_bundle import imgui

from scripts.ui.framework import imgui_ctx, theme
from scripts.ui.widgets.base import Widget

__all__ = ("ConfirmModal",)


@dataclass(frozen=True)
class _ConfirmPayload:
    title: str
    message: str
    confirm_label: str
    cancel_label: str
    on_confirm: Callable[[], None]


class ConfirmModal(Widget):
    """Stateful confirmation modal dialog reusable across any panel."""

    def __init__(
        self,
        widget_id: str = "confirm_modal",
        *,
        button_width: float = 110.0,
        wrap_em: float = 24.0,
    ) -> None:
        super().__init__(widget_id)
        self._button_width = button_width
        self._wrap_em = wrap_em
        self._pending: _ConfirmPayload | None = None
        self._should_open: bool = False

    def open(
        self,
        title: str,
        message: str,
        confirm_label: str,
        on_confirm: Callable[[], None],
        *,
        cancel_label: str = "Cancel",
    ) -> None:
        """Schedule the confirmation modal to open on the next frame."""
        self._pending = _ConfirmPayload(
            title=title,
            message=message,
            confirm_label=confirm_label,
            cancel_label=cancel_label,
            on_confirm=on_confirm,
        )
        self._should_open = True

    def reset(self) -> None:
        """Clear any pending or visible confirmation state."""
        self._pending = None
        self._should_open = False

    def draw(self) -> None:
        """Render the modal when active and run ``on_confirm`` if confirmed."""
        request = self._pending
        if request is None:
            return

        confirmed = False
        with self.scoped_id():
            if self._should_open:
                imgui.open_popup(request.title)
                self._should_open = False

            center = imgui.get_main_viewport().get_center()
            imgui.set_next_window_pos(
                center, int(imgui.Cond_.appearing), imgui.ImVec2(0.5, 0.5)
            )
            with imgui_ctx.popup_modal(
                request.title, None, int(imgui.WindowFlags_.always_auto_resize)
            ) as (opened, _visible):
                if not opened:
                    self._pending = None
                    return

                with theme.text_wrap(imgui.get_font_size() * self._wrap_em):
                    imgui.text_wrapped(request.message)
                imgui.separator()

                size = imgui.ImVec2(self._button_width, 0.0)
                confirmed = imgui.button(request.confirm_label, size)
                imgui.same_line()
                cancel_clicked = imgui.button(request.cancel_label, size)
                cancelled = cancel_clicked or imgui.is_key_pressed(imgui.Key.escape)

                if confirmed or cancelled:
                    self._pending = None
                    imgui.close_current_popup()

        if confirmed:
            request.on_confirm()
