"""Start screen: recent projects and open-folder action."""

from __future__ import annotations

import logging
import time
from contextlib import nullcontext
from typing import TYPE_CHECKING

from imgui_bundle import imgui

from scripts.core import events, limits
from scripts.ui import widgets
from scripts.ui.framework import icons, theme
from scripts.ui.panels.base import Panel

if TYPE_CHECKING:
    import plyunit
    from scripts.services.project import ProjectService

__all__ = ("StartScreen",)

logger = logging.getLogger(__name__)


def _format_age(timestamp: float) -> str:
    if timestamp <= 0:
        return ""
    delta = max(0.0, time.time() - timestamp)
    if delta < 60:
        return "recently"
    if delta < 3600:
        return f"{int(delta // 60)} minutes ago"
    if delta < 86400:
        return f"{int(delta // 3600)} hours ago"
    return f"{int(delta // 86400)} days ago"


class StartScreen(Panel):
    """Project picker shown before a project is open."""

    def __init__(self, ctx: ProjectService, bus: plyunit.EventBus) -> None:
        super().__init__(ctx, bus)
        self.error: str = ""
        self._pending_removal: str | None = None

    def draw(self) -> None:
        with widgets.viewport_window("##start_screen"):
            widgets.vspace(24)
            imgui.text("Plyunit Editor")
            imgui.same_line()
            imgui.text_disabled(f"v{limits.APP_VERSION}")
            is_dark = self.ctx.global_.is_dark_theme
            widgets.align_right(
                widgets.theme_toggle_width(is_dark=is_dark, show_label=True),
                same_line=True,
            )
            if widgets.theme_toggle(
                is_dark=is_dark, id_suffix="start_theme", show_label=True
            ):
                self.bus.publish(events.APP_TOGGLE_THEME)
            imgui.text_disabled(
                "Open a folder as a project to start editing map or assets"
            )
            widgets.vspace(16)

            if widgets.icon_button(
                icons.FOLDER_OPEN,
                text="Open Folder...",
                size=imgui.ImVec2(180, 34),
                transparent=False,
            ):
                self.bus.publish(events.APP_OPEN_FOLDER_PROJECT)

            if self.error:
                widgets.vspace(8)
                widgets.error_text(self.error, wrapped=True)

            widgets.vspace(20)
            imgui.separator()
            imgui.text("Last Project")
            widgets.vspace(6)

            self._draw_recents()

        if self._pending_removal is not None:
            self.ctx.global_.remove_project(self._pending_removal)
            self._pending_removal = None

    def _draw_recents(self) -> None:
        if not self.ctx.global_.recent_projects:
            imgui.text_disabled("(No Project Yet)")
            return

        with widgets.bordered_child("##recents"):
            for index, entry in enumerate(self.ctx.global_.recent_projects):
                with theme.id_scope(index):
                    exists = entry.exists
                    with nullcontext() if exists else theme.muted_text():
                        label = icons.with_icon(icons.FOLDER, entry.name)
                        clicked, _ = imgui.selectable(
                            f"{label}###recent{index}",
                            False,
                            imgui.SelectableFlags_.allow_double_click,
                        )

                    imgui.same_line()
                    imgui.text_disabled(entry.path)
                    age = _format_age(entry.opened_at)
                    if age:
                        imgui.same_line()
                        imgui.text_disabled(f"- {age}")
                    if not exists:
                        imgui.same_line()
                        imgui.text_disabled("[Missing Folder]")

                    widgets.align_right(widgets.button_width("X"), same_line=True)
                    if imgui.small_button(f"X##remove{index}"):
                        self._pending_removal = entry.path

                    if clicked and exists:
                        self.bus.publish(
                            events.APP_OPEN_PROJECT_BY_PATH, path=entry.path
                        )
                    elif clicked and not exists:
                        self.error = f"Folder can't find: {entry.path}"
