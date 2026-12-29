from __future__ import annotations

import sys
import time
from pathlib import Path
from unittest.mock import patch

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

import plyunit  # noqa: E402
from scripts.core import events  # noqa: E402
from scripts.core.models.document import DocumentKind  # noqa: E402
from scripts.core.models.map_document import MapDocument  # noqa: E402
from scripts.core.models.scan_types import JSON_KIND_MAP, JSON_KIND_OTHER  # noqa: E402
from scripts.core.models.tab_actions import TabAction, TabActionKind  # noqa: E402
from tests.conftest import make_document_service  # noqa: E402
from scripts.services.jobs import JobService  # noqa: E402
from scripts.utils.map_io import load_map_document  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402
from scripts.services.scan import classify_json  # noqa: E402


def test_document_service_does_not_duplicate_app_save_subscription(
    tmp_path: Path,
) -> None:
    project = ProjectService(global_config_path=tmp_path / "settings.json")
    bus = plyunit.EventBus()
    calls: list[str] = []

    docs = make_document_service(project=project, bus=bus)
    docs.save_active = lambda: calls.append("doc_save") or True  # type: ignore[method-assign]
    docs.subscribe()

    bus.subscribe(events.APP_SAVE, lambda: calls.append("app_save"))
    bus.publish(events.APP_SAVE)

    assert calls == ["app_save"]


def test_classify_json_rejects_old_scene_and_generic_settings(tmp_path: Path) -> None:
    old_scene = tmp_path / "scene.json"
    old_scene.write_text('{"version": 1, "nodes": []}', encoding="utf-8")
    assert classify_json(old_scene) == JSON_KIND_OTHER

    generic_cfg = tmp_path / "config.json"
    generic_cfg.write_text('{"settings": {"theme": "dark"}}', encoding="utf-8")
    assert classify_json(generic_cfg) == JSON_KIND_OTHER

    real_map = tmp_path / "level.json"
    real_map.write_text(
        '{"version": "2.0", "map_type": "orthogonal", '
        '"settings": {"tile_size": [16, 16], "chunk_size": 16}}',
        encoding="utf-8",
    )
    assert classify_json(real_map) == JSON_KIND_MAP


def test_document_service_new_open_save_tab_and_save_as_map(tmp_path: Path) -> None:
    project = ProjectService(global_config_path=tmp_path / "settings.json")
    project.open_project(tmp_path)
    bus = plyunit.EventBus()
    docs = make_document_service(project=project, bus=bus)
    docs.subscribe()

    first_path = tmp_path / "first.json"
    second_path = tmp_path / "second.json"

    with patch(
        "scripts.services.documents.service.ask_save_json", return_value=first_path
    ):
        assert docs.on_new_map() is True

    assert first_path.is_file()
    doc = project.workspace.active
    assert isinstance(doc, MapDocument)
    assert doc.kind is DocumentKind.MAP

    doc.set_tile("1", 0, 0, 1)
    doc.mark_dirty()

    # Save via TabActionKind.SAVE (async via JobService)
    bus.publish(events.TAB_ACTION_REQUEST, [TabAction(TabActionKind.SAVE, 0)])
    docs.jobs.shutdown(wait=True)
    docs.jobs.pump()
    assert not doc.dirty
    reloaded = load_map_document(first_path)
    assert reloaded.get_tile("1", 0, 0) == 1

    # Save As writes to a new path
    with patch(
        "scripts.services.documents.service.ask_save_json", return_value=second_path
    ):
        assert docs.save_active_as() is True
    assert second_path.is_file()
    assert project.workspace.active is not None
    assert project.workspace.active.path == second_path.resolve()

    # Open existing map via MAP_OPEN_REQUESTED
    bus.publish(events.MAP_OPEN_REQUESTED, first_path)
    assert len(project.workspace.tabs) == 2
    assert project.workspace.active is not None
    assert project.workspace.active.path == first_path.resolve()

    # CLOSE_OTHERS & CLOSE_ALL
    bus.publish(
        events.TAB_ACTION_REQUEST,
        [TabAction(TabActionKind.CLOSE_OTHERS, project.workspace.active_index)],
    )
    assert len(project.workspace.tabs) == 1
    bus.publish(events.TAB_ACTION_REQUEST, [TabAction(TabActionKind.CLOSE_ALL)])
    assert project.workspace.is_empty


def test_document_service_async_bake_tracks_mid_bake_edits(tmp_path: Path) -> None:
    project = ProjectService(global_config_path=tmp_path / "settings.json")
    project.open_project(tmp_path)
    bus = plyunit.EventBus()
    jobs = JobService(max_workers=2)
    docs = make_document_service(project=project, bus=bus, jobs=jobs)
    docs.subscribe()

    bake_events: list[tuple[bool, str]] = []
    bus.subscribe(
        events.MAP_BAKE_STATUS, lambda baking, msg: bake_events.append((baking, msg))
    )

    target = tmp_path / "async_map.json"
    doc = MapDocument.new_empty(path=target)
    doc.set_tile("1", 1, 1, 1)
    doc.mark_dirty()
    project.workspace.add(doc)

    assert docs.save_tab(0) is True
    assert doc.is_baking is True
    assert bake_events[0][0] is True

    # Edit mid-bake: revision advances, so on_done must keep doc dirty!
    doc.set_tile("1", 2, 2, 1)
    doc.mark_dirty()

    deadline = time.monotonic() + 3.0
    while jobs.pending_count > 0 and time.monotonic() < deadline:
        jobs.pump()
        time.sleep(0.01)
    jobs.shutdown(wait=True)

    assert doc.is_baking is False
    assert doc.dirty is True
    assert target.is_file()
    assert bake_events[-1][0] is False


def test_stale_async_save_does_not_overwrite_newer_save_as_path(tmp_path: Path) -> None:
    project = ProjectService(global_config_path=tmp_path / "settings.json")
    project.open_project(tmp_path)
    bus = plyunit.EventBus()
    jobs = JobService(max_workers=1)
    docs = make_document_service(project=project, bus=bus, jobs=jobs)

    path_a = tmp_path / "a.json"
    path_b = tmp_path / "b.json"
    doc = MapDocument.new_empty(path=path_a)
    doc.set_tile("1", 0, 0, 1)
    doc.mark_dirty()
    project.workspace.add(doc)

    # Queue async save to a.json, then immediately Save As to b.json
    assert docs.save_tab(0) is True
    docs.save_map_sync(doc, path_b)
    assert doc.file_path == path_b.resolve()
    assert doc.dirty is False

    # Drain the older async bake for a.json
    deadline = time.monotonic() + 3.0
    while jobs.pending_count > 0 and time.monotonic() < deadline:
        jobs.pump()
        time.sleep(0.01)
    jobs.shutdown(wait=True)

    # Older bake MUST NOT revert file_path back to a.json
    assert doc.file_path == path_b.resolve()
    assert doc.dirty is False


def test_document_service_save_respects_project_auto_clear_sync_and_async(
    tmp_path: Path,
) -> None:
    import json

    from scripts.core.models.map_document import ChunkModel

    def _make_doc(path: Path) -> MapDocument:
        d = MapDocument.new_empty(path=path)
        d.settings.encoding = "array"
        d.settings.chunk_size = 2
        d.chunks["0,0"] = ChunkModel(chunk_x=0, chunk_y=0, layers={"1": [1, 0, 0, 0]})
        d.chunks["1,0"] = ChunkModel(chunk_x=1, chunk_y=0, layers={"1": [0, 0, 0, 0]})
        d.chunks["2,0"] = ChunkModel(chunk_x=2, chunk_y=0, layers={})
        return d

    # Project with toggle OFF
    proj_off = ProjectService(global_config_path=tmp_path / "settings.json")
    off_root = tmp_path / "proj_off"
    off_root.mkdir()
    proj_off.open_project(off_root)
    proj_off.project.auto_clear_empty_chunks = False
    docs_off = make_document_service(
        project=proj_off, bus=plyunit.EventBus()
    )
    sync_off = off_root / "sync_off.json"
    doc_off = _make_doc(sync_off)
    docs_off.save_map_sync(doc_off, sync_off)
    assert sorted(json.loads(sync_off.read_text(encoding="utf-8"))["chunks"]) == [
        "0,0",
        "1,0",
        "2,0",
    ]

    # Project with toggle ON (sync + async)
    proj_on = ProjectService(global_config_path=tmp_path / "settings.json")
    on_root = tmp_path / "proj_on"
    on_root.mkdir()
    proj_on.open_project(on_root)
    proj_on.project.auto_clear_empty_chunks = True
    jobs = JobService(max_workers=1)
    docs_on = make_document_service(
        project=proj_on, bus=plyunit.EventBus(), jobs=jobs
    )

    sync_on = on_root / "sync_on.json"
    doc_on = _make_doc(sync_on)
    docs_on.save_map_sync(doc_on, sync_on)
    assert list(json.loads(sync_on.read_text(encoding="utf-8"))["chunks"]) == ["0,0"]
    assert sorted(doc_on.chunks.keys()) == ["0,0", "1,0", "2,0"]

    async_on = on_root / "async_on.json"
    doc_async = _make_doc(async_on)
    proj_on.workspace.add(doc_async)
    assert docs_on.save_tab(0) is True
    deadline = time.monotonic() + 3.0
    while jobs.pending_count > 0 and time.monotonic() < deadline:
        jobs.pump()
        time.sleep(0.01)
    jobs.shutdown(wait=True)
    assert list(json.loads(async_on.read_text(encoding="utf-8"))["chunks"]) == ["0,0"]
    assert sorted(doc_async.chunks.keys()) == ["0,0", "1,0", "2,0"]


def test_saving_image_type_switch_persists_when_reopened_in_same_session(
    tmp_path: Path,
) -> None:
    from scripts.core.models.asset_document import ImageDocument
    from scripts.core.models.texture_params import TextureParams
    from scripts.services.assets import AssetEntry, AssetService

    class _FakeRegionHandle:
        def __init__(
            self,
            texture_id: str,
            parent_id: str,
            source_rect: tuple[float, float, float, float],
            raw_texture: object,
        ) -> None:
            self.texture_id = texture_id
            self.parent_id = parent_id
            self.source_rect = source_rect
            self.raw_texture = raw_texture
            self._is_root = parent_id == texture_id
            self._owns_texture = self._is_root

        def derive(
            self,
            *,
            texture_id: str,
            parent_id: str,
            source_rect: tuple[float, float, float, float],
        ) -> _FakeRegionHandle:
            return _FakeRegionHandle(
                texture_id, parent_id, source_rect, self.raw_texture
            )

    class _RawTex:
        id = 77
        width = 64
        height = 64

    img_path = tmp_path / "tileset.png"
    img_path.write_bytes(b"fake")

    project = ProjectService(global_config_path=tmp_path / "settings.json")
    project.open_project(tmp_path)
    bus = plyunit.EventBus()
    refreshes: list[str] = []
    bus.subscribe(events.APP_REFRESH_ASSETS, lambda: refreshes.append("refresh"))

    assets = AssetService(asset_base_path=tmp_path)
    root = _FakeRegionHandle("tileset", "tileset", (0.0, 0.0, 64.0, 64.0), _RawTex())
    assets._put(root)  # type: ignore[arg-type]
    assets._configs["tileset"] = AssetEntry(
        image_path=img_path.resolve(),
        config_path=None,
        type="image",
        texture=TextureParams(),
        name="tileset",
    )

    docs = make_document_service(project=project, assets=assets, bus=bus)
    assert docs.on_open_asset_request("tileset") is True
    doc = project.workspace.active
    assert isinstance(doc, ImageDocument)
    assert doc.asset_type == "image"
    assert doc.config_path is None

    # Switch standalone image -> spritesheet, add region, save
    assert doc.set_asset_type("spritesheet") is True
    doc.regions.append(
        root.derive(
            texture_id="field",
            parent_id="tileset",
            source_rect=(0.0, 0.0, 16.0, 16.0),
        )
    )
    assert docs.save_tab(0) is True
    assert doc.config_path == img_path.with_name("tileset.json").resolve()
    assert refreshes == ["refresh"]
    assert "field" in assets.list_texture_ids()
    assert "tileset" not in assets.list_texture_ids()

    # Close and reopen in the same session: must stay spritesheet with regions
    docs.on_handle_tab_actions([TabAction(TabActionKind.CLOSE, 0, force=True)])
    assert docs.on_open_asset_request("tileset") is True
    reopened = project.workspace.active
    assert isinstance(reopened, ImageDocument)
    assert reopened.asset_type == "spritesheet"
    assert reopened.config_path == doc.config_path
    assert [r.texture_id for r in reopened.regions] == ["field"]

    # Saving again updates tileset.json in place (no tileset(1).json duplicate)
    assert docs.save_tab(0) is True
    assert not img_path.with_name("tileset(1).json").exists()
    assert len(refreshes) == 1

    # Convert back spritesheet -> standalone image, save, close, reopen
    assert reopened.set_asset_type("image") is True
    assert docs.save_tab(0) is True
    assert "field" not in assets.list_texture_ids()
    assert "tileset" in assets.list_texture_ids()

    docs.on_handle_tab_actions([TabAction(TabActionKind.CLOSE, 0, force=True)])
    assert docs.on_open_asset_request("tileset") is True
    reopened_img = project.workspace.active
    assert isinstance(reopened_img, ImageDocument)
    assert reopened_img.asset_type == "image"
    assert reopened_img.config_path == img_path.with_name("tileset.json").resolve()


def test_document_service_subscribe_unsubscribe_and_detach(tmp_path: Path) -> None:
    project = ProjectService(global_config_path=tmp_path / "settings.json")
    project.open_project(tmp_path)
    bus = plyunit.EventBus()
    docs = make_document_service(project=project, bus=bus)

    # Already subscribed in __init__; calling again is idempotent
    docs.subscribe()
    assert docs._subscribed is True

    docs.on_detach(None)
    assert docs._subscribed is False

    # Calling unsubscribe again is a no-op
    docs.unsubscribe()
    assert docs._subscribed is False

    # Events should no longer trigger after detach
    bus.publish(events.TAB_ACTION_REQUEST, [TabAction(TabActionKind.NEW_MAP)])
    assert project.workspace.is_empty


def test_document_service_open_asset_missing_and_already_open(tmp_path: Path) -> None:
    from unittest.mock import MagicMock

    from scripts.core.models.asset_document import ImageDocument
    from scripts.core.models.texture_params import TextureParams
    from scripts.services.assets import AssetEntry

    project = ProjectService(global_config_path=tmp_path / "settings.json")
    project.open_project(tmp_path)
    bus = plyunit.EventBus()
    assets = MagicMock()
    assets.get_config_for.return_value = None
    docs = make_document_service(project=project, assets=assets, bus=bus)

    assert docs.on_open_asset_request("missing") is False

    # Valid asset opens, fits, resets, switches canvas
    doc = ImageDocument(
        kind=DocumentKind.IMAGE,
        asset_id="hero",
        image_path=tmp_path / "hero.png",
        config_path=None,
        asset_type="image",
        texture_property=TextureParams(),
        asset_name="hero",
    )
    assets.get_config_for.return_value = AssetEntry(
        image_path=tmp_path / "hero.png",
        config_path=None,
        type="image",
        texture=TextureParams(),
        name="hero",
    )
    assets.build_image_document.return_value = doc
    assert docs.on_open_asset_request("hero") is True
    assert docs.image_canvas.fit_asset.called
    assert docs.image_canvas.set_active.called

    # Opening a map switches away from image; reopening hero activates existing tab
    map_doc = MapDocument.new_empty(path=tmp_path / "m.json")
    project.workspace.add(map_doc)
    assert project.workspace.active_index == 1
    assert docs.on_open_asset_request("hero") is True
    assert project.workspace.active_index == 0
    assert assets.build_image_document.call_count == 1


def test_document_service_animation_new_open_save_as_and_errors(tmp_path: Path) -> None:
    from scripts.core.models.animation_document import AnimationDocument

    project = ProjectService(global_config_path=tmp_path / "settings.json")
    project.open_project(tmp_path)
    bus = plyunit.EventBus()
    refreshes: list[str] = []
    bus.subscribe(events.APP_REFRESH_ASSETS, lambda: refreshes.append("refresh"))
    docs = make_document_service(project=project, bus=bus)

    # Cancelled new animation dialog
    with patch(
        "scripts.services.documents.service.ask_save_json", return_value=None
    ):
        assert docs.on_new_animation() is False

    # OSError while saving new animation
    anim_path = tmp_path / "hero.anim.json"
    with (
        patch(
            "scripts.services.documents.service.ask_save_json",
            return_value=anim_path,
        ),
        patch.object(
            AnimationDocument, "save", side_effect=OSError("disk full")
        ),
    ):
        assert docs.on_new_animation() is False

    # Successful new animation creates, refreshes, and opens
    with patch(
        "scripts.services.documents.service.ask_save_json",
        return_value=anim_path,
    ):
        assert docs.on_new_animation(initial_dir=tmp_path) is True
    assert anim_path.is_file()
    assert refreshes == ["refresh"]
    assert isinstance(project.workspace.active, AnimationDocument)
    assert docs.animation_canvas.fit_animation.called

    # Re-opening same animation activates existing tab instead of duplicating
    assert docs.on_open_animation_request(anim_path) is True
    assert len(project.workspace.tabs) == 1

    # Opening missing/corrupt animation returns False
    assert docs.on_open_animation_request(tmp_path / "does_not_exist.json") is False

    # Save active animation
    assert docs.save_active() is True

    # Save As to new path
    anim_copy = tmp_path / "hero_copy.anim.json"
    with patch(
        "scripts.services.documents.service.ask_save_json",
        return_value=anim_copy,
    ):
        assert docs.save_active_as() is True
    assert anim_copy.is_file()
    assert len(refreshes) == 2

    # Save As cancelled
    with patch(
        "scripts.services.documents.service.ask_save_json", return_value=None
    ):
        assert docs.save_active_as() is False

    # Save As failure
    with (
        patch(
            "scripts.services.documents.service.ask_save_json",
            return_value=tmp_path / "fail.json",
        ),
        patch.object(AnimationDocument, "save", side_effect=OSError("nope")),
    ):
        assert docs.save_active_as() is False


def test_document_service_map_new_open_save_error_paths(tmp_path: Path) -> None:
    project = ProjectService(global_config_path=tmp_path / "settings.json")
    project.open_project(tmp_path)
    bus = plyunit.EventBus()
    docs = make_document_service(project=project, bus=bus)

    # New map cancelled
    with patch("scripts.services.documents.service.ask_save_json", return_value=None):
        assert docs.on_new_map() is False

    # New map failure
    with (
        patch(
            "scripts.services.documents.service.ask_save_json",
            return_value=tmp_path / "bad.json",
        ),
        patch.object(docs, "save_map_sync", side_effect=RuntimeError("boom")),
    ):
        assert docs.on_new_map() is False

    # Open map via dialog cancelled
    with patch("scripts.services.documents.service.ask_open_json", return_value=None):
        assert docs.on_open_map(None) is False

    # Open map via dialog with invalid file fails cleanly
    bad_map = tmp_path / "broken.json"
    bad_map.write_text("{not json", encoding="utf-8")
    with patch(
        "scripts.services.documents.service.ask_open_json", return_value=bad_map
    ):
        assert docs.on_open_map(None) is False

    # Map without path fails sync and async save
    no_path_doc = MapDocument.new_empty(path=None)
    import pytest

    with pytest.raises(ValueError, match="no save path"):
        docs.save_map_sync(no_path_doc)
    assert docs._save_map_async(no_path_doc) is False

    # Out-of-range save_tab and empty save_active/save_active_as
    assert docs.save_tab(-1) is False
    assert docs.save_tab(5) is False
    assert docs.save_active() is False
    assert docs.save_active_as() is False

    # Force-sync save error on map tab
    project.workspace.add(no_path_doc)
    assert docs.save_tab(0, force_sync=True) is False


def test_document_service_async_map_bake_error_and_stale_error(
    tmp_path: Path,
) -> None:
    project = ProjectService(global_config_path=tmp_path / "settings.json")
    project.open_project(tmp_path)
    bus = plyunit.EventBus()
    jobs = JobService(max_workers=1)
    docs = make_document_service(project=project, bus=bus, jobs=jobs)

    bake_events: list[tuple[bool, str]] = []
    bus.subscribe(
        events.MAP_BAKE_STATUS, lambda baking, msg: bake_events.append((baking, msg))
    )

    doc = MapDocument.new_empty(path=tmp_path / "err_map.json")
    project.workspace.add(doc)

    with patch(
        "scripts.services.documents.service.bake_and_write_map",
        side_effect=RuntimeError("bake boom"),
    ):
        assert docs.save_tab(0) is True
        deadline = time.monotonic() + 3.0
        while jobs.pending_count > 0 and time.monotonic() < deadline:
            jobs.pump()
            time.sleep(0.01)

    jobs.shutdown(wait=True)
    assert doc.is_baking is False
    assert bake_events[-1][0] is False
    assert "bake boom" in bake_events[-1][1]


def test_document_service_image_save_errors_and_save_as_warning(
    tmp_path: Path,
) -> None:
    from scripts.core.models.asset_document import ImageDocument
    from scripts.core.models.texture_params import TextureParams

    project = ProjectService(global_config_path=tmp_path / "settings.json")
    project.open_project(tmp_path)
    bus = plyunit.EventBus()
    docs = make_document_service(project=project, bus=bus)

    doc = ImageDocument(
        kind=DocumentKind.IMAGE,
        asset_id="sprite",
        image_path=tmp_path / "sprite.png",
        config_path=None,
        asset_type="image",
        texture_property=TextureParams(),
        asset_name="sprite",
    )
    project.workspace.add(doc)

    # Save As on ImageDocument is rejected with warning
    assert docs.save_active_as() is False

    # ImageDocument save raising exception
    with patch.object(ImageDocument, "save", side_effect=OSError("readonly")):
        assert docs.save_tab(0) is False

    # ImageDocument save setting doc.error_message
    def _save_with_error(*args: object, **kwargs: object) -> Path:
        doc.error_message = "Bad region"
        return tmp_path / "sprite.json"

    with patch.object(ImageDocument, "save", side_effect=_save_with_error):
        assert docs.save_tab(0) is False
    assert doc.error_message is None


def test_document_service_update_render_tabs_and_close_behaviors(
    tmp_path: Path,
) -> None:
    from unittest.mock import MagicMock

    project = ProjectService(global_config_path=tmp_path / "settings.json")
    project.open_project(tmp_path)
    bus = plyunit.EventBus()
    confirm_events: list[int] = []
    bus.subscribe(
        events.TAB_CLOSE_CONFIRM_REQUESTED, lambda idx: confirm_events.append(idx)
    )
    docs = make_document_service(project=project, bus=bus)
    docs.camera.pos = [10.0, 20.0]
    docs.camera.zoom = 2.0

    # No active document -> update/render_submit/store_active_camera are no-ops
    docs.update(0.016)
    docs.render_submit(MagicMock())
    docs.store_active_camera()
    assert docs._canvas_for_kind(None) is None

    map_a = MapDocument.new_empty(path=tmp_path / "a.json")
    map_b = MapDocument.new_empty(path=tmp_path / "b.json")
    project.workspace.add(map_a)
    project.workspace.add(map_b)

    # Update & render route to active map canvas
    docs.update(0.016, imgui_wants_mouse=True, imgui_wants_keyboard=True)
    assert docs.map_canvas.imgui_wants_mouse is True
    assert docs.map_canvas.imgui_wants_keyboard is True
    docs.map_canvas.update.assert_called_once_with(0.016)
    renderer = MagicMock()
    docs.render_submit(renderer)
    docs.map_canvas.render_submit.assert_called_once_with(renderer)

    # Activate same index is a no-op
    docs.activate_tab(project.workspace.active_index)
    # Activate other tab of same kind skips canvas switch
    docs.map_canvas.disable.reset_mock()
    docs.activate_tab(0)
    assert docs.map_canvas.disable.call_count == 0

    # Close out of range returns False
    assert docs.close_tab(-1) is False
    assert docs.close_tab(99) is False

    # Close dirty tab without force emits confirmation & sets close_prompt_index
    map_a.mark_dirty()
    assert docs.close_tab(0) is False
    assert docs.close_prompt_index == 0
    assert confirm_events == [0]

    # close_all_tabs stops when it encounters a dirty tab
    docs.close_all_tabs()
    assert len(project.workspace.tabs) == 1
    assert project.workspace.tabs[0] is map_a

    # close_other_tabs out of range is a no-op
    docs.close_other_tabs(99)

    # close_tabs_for_path force-closes matching dirty tab and switches canvas to None
    docs.close_tabs_for_path(tmp_path / "a.json")
    assert project.workspace.is_empty
    assert docs.close_prompt_index is None

