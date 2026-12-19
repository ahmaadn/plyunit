"""Assets menu items registered into the main menu bar."""

from __future__ import annotations

from typing import TYPE_CHECKING

from scripts.core import events
from scripts.ui import widgets
from scripts.ui.framework import icons
from scripts.ui.menus.registry import MenuContext, register_menu

if TYPE_CHECKING:
    import plyunit

__all__ = ("draw_assets_menu", "render_assets_menu")


def draw_assets_menu(bus: plyunit.EventBus) -> None:
    with widgets.menu("Assets") as assets_open:
        if assets_open and widgets.menu_item(
            "Rescan Folder", icon=icons.REFRESH, shortcut="F5"
        ):
            bus.publish(events.APP_REFRESH_ASSETS)


@register_menu("assets", order=40)
def render_assets_menu(ctx: MenuContext) -> None:
    draw_assets_menu(ctx.bus)
