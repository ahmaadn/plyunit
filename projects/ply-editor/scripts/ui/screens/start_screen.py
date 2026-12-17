"""Start screen: recent projects and an open-folder action.

Shown when the editor has no active project — on first launch, or after
the user chooses ``File > Open Project``. When ``last_project`` in the
global config is still valid, the application opens it immediately and
this screen is skipped.
"""

from __future__ import annotations

import logging
import time
from contextlib import nullcontext

from imgui_bundle import imgui

import plyunit
from scripts.app import events
from scripts.app.context import Context
from scripts.ui import icons, theme, widgets
from scripts.ui.panel import Panel

__all__ = ("StartScreen",)


logger = logging.getLogger(__name__)


def _format_age(timestamp: float) -> str:
    """Format a timestamp as a short relative age.

    Args:
        timestamp: Unix time in seconds. Non-positive values yield an
            empty string.

    Returns:
        An empty string when ``timestamp`` is non-positive, otherwise a
        short relative phrase (``"recently"``, or minutes, hours, or
        days ago).
    """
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
    """Project picker shown before a project is open.

    Attributes:
        error: Last error message, or an empty string.

    Events:
        APP_OPEN_PROJECT_BY_PATH
        APP_OPEN_FOLDER_PROJECT
    """

    def __init__(self, ctx: Context, bus: plyunit.EventBus) -> None:
        """Accept the standard panel wiring; no extra state."""
        super().__init__(ctx, bus)
        self.error: str = ""
        self._pending_removal: str | None = None

    def draw(self) -> None:
        """Draw the start screen filling the main viewport."""
        with widgets.viewport_window("##start_screen"):
            widgets.vspace(24)
            imgui.text("Plyunit Editor")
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
        """Draw the recent-project list, or a placeholder when empty."""
        if not self.ctx.global_.recent_projects:
            imgui.text_disabled("(No Project Yet)")
            return

        with widgets.bordered_child("##recents"):
            for index, entry in enumerate(self.ctx.global_.recent_projects):
                exists = entry.exists
                with nullcontext() if exists else theme.muted_text():
                    clicked, _ = imgui.selectable(
                        f"{icons.with_icon(icons.FOLDER, entry.name)}###recent{index}",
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
                    self.bus.publish(events.APP_OPEN_PROJECT_BY_PATH, path=entry.path)
                elif clicked and not exists:
                    self.error = f"Folder can't find: {entry.path}"

