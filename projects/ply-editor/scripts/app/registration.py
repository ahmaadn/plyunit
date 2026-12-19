"""Side-effect imports that register decorator-based panels, drawers, and menus."""

from __future__ import annotations

from scripts.ui.inspectors import (
    components as _components,  # noqa: F401
    fields as _fields,  # noqa: F401
)
from scripts.ui.menus import (
    assets_menu as _assets_menu,  # noqa: F401
    edit_menu as _edit_menu,  # noqa: F401
    file_menu as _file_menu,  # noqa: F401
    view_menu as _view_menu,  # noqa: F401
)
from scripts.ui.panels import (
    asset_browser as _asset_browser,  # noqa: F401
    console as _console,  # noqa: F401
    hierarchy as _hierarchy,  # noqa: F401
    inspector as _inspector,  # noqa: F401
    viewport as _viewport,  # noqa: F401
)


def register_editor_extensions() -> None:
    """Trigger registration of all panels, menus, and inspector drawers."""
