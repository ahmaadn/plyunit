"""The main menu bar: File, View, and Assets menus plus the project title.

The menu is a thin view: every item publishes an intent on the event
bus; the composition root turns intents into commands. The only state
it mutates directly is ephemeral layout state (sidebar visibility and
width), which belongs to the view layer.
"""

from __future__ import annotations

from imgui_bundle import imgui

import plyunit
from scripts.app import events
from scripts.app.context import Context
from scripts.ui import icons, widgets
from scripts.ui.layout import DockLayout
from scripts.ui.panel import Panel

__all__ = ("MainMenuBar",)


class MainMenuBar(Panel):
    """Draws the editor's main menu bar.

    The shared app context and event bus are auto-attached by
    :meth:`Panel.__new__`.

    Args:
        layout: The dock layout (sidebar toggles and widths).
    """

    def __init__(self, ctx: Context, bus: plyunit.EventBus, layout: DockLayout) -> None:
        """Store the dock layout used by the View menu.

        Args:
            ctx: Shared app context.
            bus: Editor event bus.
            layout: Sidebar visibility and widths.
        """
        super().__init__(ctx, bus)
        self._layout = layout

    def draw(self) -> None:
        """Draw the main menu bar, centered project title, and theme toggle."""
        with widgets.main_menu_bar() as opened:
            if not opened:
                return

            with widgets.menu("File") as file_open:
                if file_open:
                    if widgets.menu_item("Open Folder...", icon=icons.FOLDER_OPEN):
                        self.bus.publish(events.APP_OPEN_FOLDER_PROJECT)
                    imgui.separator()
                    if widgets.menu_item("New Map", shortcut="Ctrl+N"):
                        self.bus.publish(events.APP_NEW_MAP)
                    if widgets.menu_item("New Animation...", icon=icons.FILM):
                        self.bus.publish(events.APP_NEW_ANIMATION)
                    if widgets.menu_item("Save", icon=icons.SAVE, shortcut="Ctrl+S"):
                        self.bus.publish(events.APP_SAVE)
                    imgui.separator()
                    if widgets.menu_item("Close Project", icon=icons.CLOSE):
                        self.bus.publish(events.APP_CLOSE_PROJECT)

            with widgets.menu("View") as view_open:
                if view_open:
                    for label, shortcut, attr in (
                        ("Left Sidebar", "Ctrl+B", "show_left"),
                        ("Right Sidebar", "Ctrl+J", "show_right"),
                        ("Show Tabs", "", "show_tabs"),
                    ):
                        clicked, value = widgets.menu_toggle(
                            label, getattr(self._layout, attr), shortcut=shortcut
                        )
                        if clicked:
                            setattr(self._layout, attr, value)

                    imgui.separator()
                    is_dark = self.ctx.global_.is_dark_theme
                    theme_icon = icons.MOON if is_dark else icons.SUN
                    if widgets.menu_toggle("Dark Theme", is_dark, icon=theme_icon)[0]:
                        self.bus.publish(events.APP_TOGGLE_THEME)
                    if widgets.menu_item("Reset Sidebar Widths", icon=icons.REFRESH):
                        self._layout.reset_widths()

            with widgets.menu("Assets") as assets_open:
                if assets_open and widgets.menu_item(
                    "Rescan Folder", icon=icons.REFRESH, shortcut="F5"
                ):
                    self.bus.publish(events.APP_REFRESH_ASSETS)

            # Project title, centered in the menu bar. Read live from the
            # project service so it can never go stale.
            name = (
                self.ctx.project.name
                if self.ctx.project and self.ctx.project_active
                else ""
            )
            title = f"Project: {name or '(No Project)'}"
            title_size = imgui.calc_text_size(title)
            imgui.same_line((imgui.get_window_width() - title_size.x) * 0.5)
            imgui.text_disabled(title)

            is_dark = self.ctx.global_.is_dark_theme
            widgets.align_right(
                widgets.theme_toggle_width(is_dark=is_dark), same_line=True
            )
            if widgets.theme_toggle(is_dark=is_dark, id_suffix="menubar_theme"):
                self.bus.publish(events.APP_TOGGLE_THEME)
