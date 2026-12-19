from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

import plyunit  # noqa: E402
from scripts.core import events  # noqa: E402
from scripts.core.models.document import DocumentKind  # noqa: E402
from scripts.core.models.map_document import MapDocument  # noqa: E402
from scripts.core.models.scan_types import JSON_KIND_MAP  # noqa: E402
from scripts.core.models.tab_actions import TabAction, TabActionKind  # noqa: E402
from scripts.core.node_ref import NodeRef  # noqa: E402
from scripts.services.document_service import DocumentService  # noqa: E402
from scripts.services.project_service import ProjectService  # noqa: E402
from scripts.services.scan_service import classify_json  # noqa: E402
from scripts.services.scene_gateway import SceneGateway  # noqa: E402
from scripts.services.selection_service import SelectionService  # noqa: E402


def test_document_service_does_not_duplicate_app_save_subscription(
    tmp_path: Path,
) -> None:
    project = ProjectService(global_config_path=tmp_path / "settings.json")
    bus = plyunit.EventBus()
    calls: list[str] = []

    docs = DocumentService(project=project, bus=bus)
    docs.save_active = lambda: calls.append("doc_save") or True  # type: ignore[method-assign]
    docs.subscribe()

    # Only EditorApp subscribes to APP_SAVE.
    bus.subscribe(events.APP_SAVE, lambda: calls.append("app_save"))
    bus.publish(events.APP_SAVE)

    assert calls == ["app_save"]


def test_asset_changed_dead_event_removed() -> None:
    assert not hasattr(events, "ASSET_CHANGED")


def test_classify_json_recognizes_scene_version_and_nodes(tmp_path: Path) -> None:
    scene_file = tmp_path / "level.json"
    scene_file.write_text('{"version": 1, "nodes": []}', encoding="utf-8")
    assert classify_json(scene_file) == JSON_KIND_MAP


def test_document_service_new_open_save_tab_and_save_as_map(tmp_path: Path) -> None:
    project = ProjectService(global_config_path=tmp_path / "settings.json")
    project.open_project(tmp_path)
    bus = plyunit.EventBus()
    gw = SceneGateway()
    docs = DocumentService(project=project, bus=bus, scene_gateway=gw)
    docs.subscribe()

    first_path = tmp_path / "first.json"
    second_path = tmp_path / "second.json"

    with patch(
        "scripts.services.document_service.ask_save_json", return_value=first_path
    ):
        assert docs.on_new_map() is True

    assert first_path.is_file()
    assert project.workspace.active is not None
    assert project.workspace.active.kind is DocumentKind.MAP

    gw.create_node("sprite", None, name="Hero")
    project.workspace.active.mark_dirty()

    # Save via TabActionKind.SAVE
    bus.publish(events.TAB_ACTION_REQUEST, [TabAction(TabActionKind.SAVE, 0)])
    assert not project.workspace.active.dirty
    reloaded = MapDocument.load_from_file(first_path)
    assert len(reloaded.nodes_snapshot) == 1
    assert reloaded.nodes_snapshot[0]["name"] == "Hero"

    # Save As writes to a new path
    with patch(
        "scripts.services.document_service.ask_save_json", return_value=second_path
    ):
        assert docs.save_active_as() is True
    assert second_path.is_file()
    assert project.workspace.active.path == second_path.resolve()

    # Open existing map via MAP_OPEN_REQUESTED
    bus.publish(events.MAP_OPEN_REQUESTED, first_path)
    assert len(project.workspace.tabs) == 2
    assert project.workspace.active.path == first_path.resolve()

    # CLOSE_OTHERS keeps active tab only
    bus.publish(
        events.TAB_ACTION_REQUEST,
        [TabAction(TabActionKind.CLOSE_OTHERS, project.workspace.active_index)],
    )
    assert len(project.workspace.tabs) == 1

    # CLOSE_ALL closes remaining clean tab
    bus.publish(events.TAB_ACTION_REQUEST, [TabAction(TabActionKind.CLOSE_ALL)])
    assert project.workspace.is_empty


def test_document_service_clears_selection_and_gateway_on_tab_switch(
    tmp_path: Path,
) -> None:
    project = ProjectService(global_config_path=tmp_path / "settings.json")
    project.open_project(tmp_path)
    bus = plyunit.EventBus()
    gw = SceneGateway()
    sel = SelectionService(gw)
    docs = DocumentService(project=project, bus=bus, scene_gateway=gw, selection=sel)
    docs.subscribe()

    map_a = tmp_path / "a.json"
    map_b = tmp_path / "b.json"
    with patch("scripts.services.document_service.ask_save_json", return_value=map_a):
        assert docs.on_new_map() is True
    uid_a = gw.create_node("sprite", None, name="NodeA")
    sel.set([NodeRef(uid_a)])
    assert sel.primary() is not None

    with patch("scripts.services.document_service.ask_save_json", return_value=map_b):
        assert docs.on_new_map() is True
    assert sel.refs() == ()
    assert gw.roots() == []

    # Switching back restores Map A snapshot
    docs.activate_tab(0)
    assert [n.name for n in gw.roots()] == ["NodeA"]
    assert sel.refs() == ()

    # Closing last tab clears both gateway and selection
    sel.set([NodeRef(gw.roots()[0].uid)])
    assert docs.close_tab(1, force=True) is True
    assert docs.close_tab(0, force=True) is True
    assert gw.roots() == []
    assert sel.refs() == ()
