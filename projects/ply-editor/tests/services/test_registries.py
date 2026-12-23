from __future__ import annotations

import sys
from pathlib import Path

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.app import registration  # noqa: E402
from scripts.ui.framework.registry import panel_types  # noqa: E402
from scripts.ui.menus.registry import menu_drawers  # noqa: E402


def test_register_editor_extensions_populates_all_registries() -> None:
    registration.register_editor_extensions()

    panels = panel_types()
    assert {
        "map_layers",
        "tileset_palette",
        "map_objects",
        "map_inspector",
        "asset_browser",
        "viewport",
        "console",
    }.issubset(panels.keys())
    assert "hierarchy" not in panels
    assert "inspector" not in panels

    menus = list(menu_drawers().keys())
    assert menus[:4] == ["file", "edit", "view", "assets"]
