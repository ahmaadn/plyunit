"""The center canvas area: where map editing happens.

:class:`EditorScreen` owns the doc tab bar and the canvas viewport — a
bare raylib area with no ImGui window covering it, so the render shows
through and mouse hit-testing does not capture input. Everything here is
a reserved seam; the map canvas, tile palette, and layer panel will be
added later.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import plyunit
from scripts.app import events
from scripts.app.context import Context
from scripts.ui import icons, widgets
from scripts.ui.layout import TAB_BAR_HEIGHT, DockLayout, Rect
from scripts.ui.menus import MainMenuBar
from scripts.ui.panel import Panel
from scripts.ui.panels.asset_properties import AssetProperties
from scripts.ui.panels.explorer import ExplorerPanel
from scripts.ui.panels.status_bar import StatusBar
from scripts.ui.panels.tabs import TabBar

if TYPE_CHECKING:
    from scripts.services.file_tree import FileTree

__all__ = ("EditorScreen",)


class EditorScreen(Panel):
    """The center canvas area of the editor.

    The shell computes the layout and hands this screen its center
    :class:`~scripts.ui.layout.Rect`; the canvas area is left free of
    ImGui windows so the raylib render behind it stays visible and does
    not capture mouse input. The shared app context and event bus are
    auto-attached by :meth:`Panel.__new__`; the layout and sub-panels
    are built in :meth:`__init__`.
    """

    def __init__(self, ctx: Context, bus: plyunit.EventBus) -> None:
        """Build the dock layout and the chrome panels it hosts."""
        super().__init__(ctx, bus)
        self.layout = DockLayout()
        self.menus = MainMenuBar(ctx, bus, self.layout)
        self.explorer = ExplorerPanel(ctx, bus)
        self.status = StatusBar(ctx, bus, self.layout)
        self.tab_bar = TabBar(ctx, bus)

        self.asset_property = AssetProperties(ctx, bus)

    def sync(self, file_tree: FileTree) -> None:
        """Rebind sub-panels to current engine services.

        Must be called after a project scan produces a file tree so the
        explorer panel picks it up.
        """
        self.explorer.sync_project(file_tree)

    def draw(self) -> None:
        """Draw the whole screen: menus, sidebars, tab bar, and status bar."""
        self.menus.draw()
        left, center, right = self.layout.compute()

        if self.layout.show_left:
            self.draw_left_sidebar(left)

        if self.layout.show_tabs:
            self._draw_tab_bar(center)

        if self.layout.show_right:
            self.draw_right_sidebar(right)

        # Draw the sidebars' splitters last, above the panels.
        if self.layout.show_left:
            self.layout.draw_splitter("left", left, is_left=True)
        if self.layout.show_right:
            self.layout.draw_splitter("right", right, is_left=False)

        self.status.draw()

    def _draw_tab_bar(self, rect) -> None:
        """Draw the document tab bar above the canvas (reserved seam).

        Args:
            rect: The center rect computed by the shell's layout.
        """

        strip = Rect(rect.x, rect.y, rect.width, min(TAB_BAR_HEIGHT, rect.height))
        with self.layout.fixed_window(
            "##center", strip, transparent=True, padding=False
        ) as opened:
            if not opened:
                return
            actions = self.tab_bar.draw() if self.tab_bar is not None else []

        # Apply actions after the window is closed so tab-list mutations do not
        # happen mid-draw of the tab bar.
        if actions:
            self.bus.publish(events.TAB_ACTION_REQUEST, actions)

    def draw_left_sidebar(self, rect: Rect) -> None:
        """Draw the left sidebar: Explorer, Assets, and Settings tabs.

        Args:
            rect: The left sidebar rect computed by the shell's layout.
        """
        with self.layout.fixed_window("##sidebar_left", rect) as win_open:
            if not win_open:
                return
            with widgets.tab_bar("##left_tabs") as has_tabs:
                if not has_tabs:
                    return
                with widgets.tab_item(
                    icons.FOLDER_EXPLORER, tooltip="Explorer"
                ) as opened:
                    if opened:
                        self.explorer.draw()
                with widgets.tab_item(icons.IMAGE, tooltip="Assets"):
                    pass
                with widgets.tab_item(icons.SETTINGS, tooltip="Settings"):
                    pass

    def draw_right_sidebar(self, rect: Rect) -> None:
        """Draw the right sidebar (reserved seam).

        Args:
            rect: The right sidebar rect computed by the shell's layout.
        """
        with self.layout.fixed_window("##sidebar_right", rect) as opened:
            if opened:
                self.asset_property.draw()
