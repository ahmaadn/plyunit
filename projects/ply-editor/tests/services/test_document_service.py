from __future__ import annotations

import sys
from pathlib import Path

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

import plyunit  # noqa: E402
from scripts.core import events  # noqa: E402
from scripts.services.document_service import DocumentService  # noqa: E402
from scripts.services.project_service import ProjectService  # noqa: E402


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
