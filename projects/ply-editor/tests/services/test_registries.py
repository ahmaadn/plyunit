from __future__ import annotations

import sys
from pathlib import Path

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.app import registration  # noqa: E402
from scripts.core.models.scene_components import Label, Sprite, Transform2D  # noqa: E402
from scripts.core.schema import iter_editable  # noqa: E402
from scripts.ui.framework.registry import panel_types  # noqa: E402
from scripts.ui.inspectors.components import component_drawer_for  # noqa: E402
from scripts.ui.inspectors.fields import field_drawer_for_spec  # noqa: E402
from scripts.ui.menus.registry import menu_drawers  # noqa: E402


def test_register_editor_extensions_populates_all_registries() -> None:
    registration.register_editor_extensions()

    panels = panel_types()
    assert {
        "hierarchy",
        "inspector",
        "asset_browser",
        "viewport",
        "console",
    }.issubset(panels.keys())

    menus = list(menu_drawers().keys())
    assert menus[:4] == ["file", "edit", "view", "assets"]

    for comp_type in (Transform2D, Sprite, Label):
        assert component_drawer_for(comp_type) is not None
        for spec in iter_editable(comp_type):
            assert field_drawer_for_spec(spec) is not None


def test_inspector_panel_header_uses_valid_allow_overlap_and_right_aligns_remove() -> None:
    from unittest.mock import patch

    from imgui_bundle import imgui

    from scripts.core.node_ref import NodeRef
    from scripts.services.history_service import HistoryService
    from scripts.services.scene_gateway import SceneGateway
    from scripts.services.selection_service import SelectionService
    from scripts.ui.panels.inspector import InspectorPanel

    gw = SceneGateway()
    history = HistoryService(gw)
    sel = SelectionService(gw)
    uid = gw.create_node("sprite", None, name="Hero")
    node = gw.find_editor(uid)
    assert node is not None
    sprite = node.get_component(Sprite)
    assert sprite is not None

    panel = InspectorPanel(gw)  # type: ignore[arg-type]
    panel.bind(gateway=gw, selection=sel, history=history)

    same_line_xs: list[float] = []
    avail = type("_Vec", (), {"x": 260.0, "y": 400.0})()
    with (
        patch.object(imgui, "push_id"),
        patch.object(imgui, "pop_id"),
        patch.object(imgui, "get_cursor_pos_x", return_value=8.0),
        patch.object(imgui, "get_content_region_avail", return_value=avail),
        patch.object(imgui, "collapsing_header", return_value=False),
        patch.object(
            imgui, "same_line", side_effect=lambda x=0.0: same_line_xs.append(x)
        ),
        patch("scripts.ui.panels.inspector.widgets.icon_button_width", return_value=24.0),
        patch("scripts.ui.panels.inspector.widgets.icon_button", return_value=False),
    ):
        panel._draw_component(NodeRef(uid), sprite, [])

    assert same_line_xs == [244.0]
