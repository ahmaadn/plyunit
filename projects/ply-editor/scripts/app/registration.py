"""Side-effect imports that register decorator-based panels and menus."""

from __future__ import annotations

from scripts.ui.menus import (
    assets_menu as _assets_menu,  # noqa: F401
    edit_menu as _edit_menu,  # noqa: F401
    file_menu as _file_menu,  # noqa: F401
    view_menu as _view_menu,  # noqa: F401
)
from scripts.ui.panels import (
    asset_browser as _asset_browser,  # noqa: F401
    console as _console,  # noqa: F401
    map_assets as _map_assets,  # noqa: F401
    map_inspector as _map_inspector,  # noqa: F401
    map_layers as _map_layers,  # noqa: F401
    map_objects as _map_objects,  # noqa: F401
    tileset_palette as _tileset_palette,  # noqa: F401
    viewport as _viewport,  # noqa: F401
)


def register_editor_extensions() -> None:
    """Trigger registration of all panels and menus."""
