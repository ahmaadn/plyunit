"""Tests for Optimize GID planning, command undo/redo, clipboard sync, and UI."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from imgui_bundle import imgui  # noqa: E402

from scripts.core.commands.map_commands import OptimizeGidsCommand  # noqa: E402
from scripts.core.models.map_document import (  # noqa: E402
    ChunkModel,
    MapDocument,
    MapObjectModel,
    TilePhysicsModel,
    TilesetEntryModel,
    build_gid_optimization_plan,
    default_box_shape,
)
from scripts.core.models.ui import StatusType  # noqa: E402
from scripts.utils.clipboard import ClipboardService  # noqa: E402
from scripts.core.models.editor_state import EditorStateService  # noqa: E402
from scripts.services.history import HistoryService  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402
from scripts.ui.panels.map_inspector import MapInspectorPanel  # noqa: E402


class _FakeLoc:
    def one(self, target: str) -> object:
        raise KeyError(target)

    def one_or_none(self, target: str) -> object | None:
        _ = target
        return None

    def group(self, tag: str) -> list[object]:
        _ = tag
        return []


class _FakeAssets:
    def try_get_asset(self, aid: str) -> None:
        _ = aid
        return None


def test_optimize_gid_prunes_unused_dedups_preferring_physics_and_compacts() -> None:
    doc = MapDocument.new_empty()
    doc.settings.chunk_size = 2
    phys = TilePhysicsModel(shape=default_box_shape(16, 16))
    doc.tilesets = {
        2: TilesetEntryModel(gid=2, asset_id="grass"),
        5: TilesetEntryModel(gid=5, asset_id="unused_a"),
        7: TilesetEntryModel(gid=7, asset_id="wall"),  # lower gid, NO physics
        9: TilesetEntryModel(gid=9, asset_id="wall", physics=phys),  # wins!
        12: TilesetEntryModel(gid=12, asset_id="unused_b", physics=phys),
        15: TilesetEntryModel(gid=15, asset_id="grass"),  # loses to gid 2
    }
    doc.set_tile("1", 0, 0, 2)
    doc.set_tile("1", 1, 0, 15)  # dup grass -> merges to 2 -> compacted 1
    doc.set_tile("1", 0, 1, 7)  # dup wall -> merges to 9 -> compacted 2
    doc.set_tile("1", 1, 1, 9)  # winning wall -> compacted 2
    # Empty chunk must stay untouched
    doc.chunks["1,0"] = ChunkModel(chunk_x=1, chunk_y=0, layers={"1": [0, 0, 0, 0]})
    doc.objects.append(
        MapObjectModel(type="door", world_x=0.0, world_y=0.0, properties={"gid": 7})
    )

    plan = build_gid_optimization_plan(doc)
    assert plan.has_changes is True
    assert plan.removed_unused == (5, 12)
    assert plan.merged_duplicates == {15: 2, 7: 9}
    assert plan.dropped_physics_count == 1  # gid 12
    assert plan.orphan_gids == ()
    assert sorted(plan.new_tilesets.keys()) == [1, 2]
    assert plan.new_tilesets[1].asset_id == "grass"
    assert plan.new_tilesets[1].physics is None
    assert plan.new_tilesets[2].asset_id == "wall"
    assert plan.new_tilesets[2].physics is not None

    summary = plan.format_summary()
    assert "Remove unused tileset entries: 2" in summary
    assert "Merge duplicate asset IDs: 2" in summary

    cmd = OptimizeGidsCommand(doc=doc, plan=plan)
    cmd.execute()

    assert sorted(doc.tilesets.keys()) == [1, 2]
    assert doc.get_tile("1", 0, 0) == 1
    assert doc.get_tile("1", 1, 0) == 1
    assert doc.get_tile("1", 0, 1) == 2
    assert doc.get_tile("1", 1, 1) == 2
    assert "1,0" in doc.chunks  # empty chunk preserved
    assert doc.objects[0].properties["gid"] == 7  # object properties untouched

    cmd.undo()
    assert sorted(doc.tilesets.keys()) == [2, 5, 7, 9, 12, 15]
    assert doc.get_tile("1", 0, 0) == 2
    assert doc.get_tile("1", 1, 0) == 15
    assert doc.get_tile("1", 0, 1) == 7
    assert doc.get_tile("1", 1, 1) == 9


def test_optimize_gid_skips_orphan_gids_and_warns() -> None:
    doc = MapDocument.new_empty()
    doc.settings.chunk_size = 2
    doc.tilesets = {
        5: TilesetEntryModel(gid=5, asset_id="stone"),
        8: TilesetEntryModel(gid=8, asset_id="dirt"),
    }
    doc.set_tile("1", 0, 0, 2)  # orphan! not in tilesets
    doc.set_tile("1", 1, 0, 5)
    doc.set_tile("1", 0, 1, 8)

    plan = build_gid_optimization_plan(doc)
    assert plan.orphan_gids == (2,)
    assert plan.gid_map == {5: 1, 8: 3}  # skips orphan gid 2!
    assert "orphan GID(s)" in plan.format_summary()

    OptimizeGidsCommand(doc=doc, plan=plan).execute()
    assert sorted(doc.tilesets.keys()) == [1, 3]
    assert doc.get_tile("1", 0, 0) == 2  # orphan preserved untouched
    assert doc.get_tile("1", 1, 0) == 1
    assert doc.get_tile("1", 0, 1) == 3


def test_optimize_gid_remaps_and_restores_clipboard_active_gid_and_baked() -> None:
    doc = MapDocument.new_empty()
    other_doc = MapDocument.new_empty()
    doc.settings.chunk_size = 2
    doc.tilesets = {
        4: TilesetEntryModel(gid=4, asset_id="a"),
        9: TilesetEntryModel(gid=9, asset_id="unused"),
    }
    doc.set_tile("1", 0, 0, 4)
    doc.chunks["0,0"].baked_physics["1"] = {"bodies": [{"world_pos": [0.0, 0.0]}]}
    doc.active_gid = 4

    clipboard = ClipboardService()
    clipboard.copy_tiles(doc, "1", (0, 0, 2, 1))
    assert clipboard.tiles_payload is not None
    clipboard.tiles_payload.gids = [4, 9]

    estate = EditorStateService()
    estate.editing_physics_gid = 4

    saved_cb: list[int] | None = None
    saved_edit: int | None = None

    def _capture() -> None:
        nonlocal saved_cb, saved_edit
        saved_cb = clipboard.snapshot_tiles_for_doc(doc)
        saved_edit = estate.editing_physics_gid

    def _remap(gid_map: dict[int, int], removed: set[int]) -> None:
        clipboard.remap_tiles_for_doc(doc, gid_map, removed)
        if estate.editing_physics_gid in gid_map:
            estate.editing_physics_gid = gid_map[estate.editing_physics_gid]
        elif estate.editing_physics_gid in removed:
            estate.editing_physics_gid = None

    def _restore() -> None:
        clipboard.restore_tiles_for_doc(doc, saved_cb)
        estate.editing_physics_gid = saved_edit

    rev_before = doc.visual_global_rev
    plan = build_gid_optimization_plan(doc)
    cmd = OptimizeGidsCommand(
        doc=doc,
        plan=plan,
        on_capture_state=_capture,
        on_remap_state=_remap,
        on_restore_state=_restore,
    )
    cmd.execute()

    assert doc.active_gid == 1
    assert estate.editing_physics_gid == 1
    assert clipboard.tiles_payload.gids == [1, 0]
    assert "1" not in doc.chunks["0,0"].baked_physics
    assert doc.visual_global_rev > rev_before

    # Undo restores everything identically
    cmd.undo()
    assert doc.active_gid == 4
    assert estate.editing_physics_gid == 4
    assert clipboard.tiles_payload.gids == [4, 9]
    assert "1" in doc.chunks["0,0"].baked_physics

    # Clipboard belonging to a DIFFERENT doc must never be modified
    clipboard.copy_tiles(other_doc, "1", (0, 0, 1, 1))
    assert clipboard.tiles_payload is not None
    clipboard.tiles_payload.gids = [4]
    clipboard.remap_tiles_for_doc(doc, {4: 1}, {9})
    assert clipboard.tiles_payload.gids == [4]


def test_optimize_gid_already_optimal_sets_status_without_undo_entry(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    doc = MapDocument.new_empty()
    doc.tilesets = {1: TilesetEntryModel(gid=1, asset_id="a")}
    doc.set_tile("1", 0, 0, 1)
    proj.workspace.add(doc)
    history = HistoryService(project=proj)
    insp = MapInspectorPanel(
        project=proj,
        metadata=MagicMock(),
        history=history,
        assets=_FakeAssets(),  # type: ignore[arg-type]
        clipboard=ClipboardService(),
        editor_state=EditorStateService(),
    )

    plan = build_gid_optimization_plan(doc)
    assert plan.has_changes is False

    insp._request_optimize_gids(doc)
    assert proj.ui.status_type is StatusType.INFO
    assert "already optimal" in proj.ui.status_msg
    assert not history.can_undo


def test_map_inspector_renders_optimize_gid_button_and_modal(tmp_path: Path) -> None:
    ctx = imgui.create_context()
    try:
        io = imgui.get_io()
        io.display_size = imgui.ImVec2(1024, 768)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
        io.fonts.add_font_default()

        proj = ProjectService(global_config_path=tmp_path / "settings.json")
        doc = MapDocument.new_empty()
        doc.tilesets = {
            5: TilesetEntryModel(gid=5, asset_id="a"),
            9: TilesetEntryModel(gid=9, asset_id="unused"),
        }
        doc.set_tile("1", 0, 0, 5)
        doc.inspector_context = "settings"
        proj.workspace.add(doc)

        history = HistoryService(project=proj)
        insp = MapInspectorPanel(
            project=proj,
            metadata=MagicMock(),
            history=history,
            assets=_FakeAssets(),  # type: ignore[arg-type]
            clipboard=ClipboardService(),
            editor_state=EditorStateService(),
        )

        insp._request_optimize_gids(doc)
        for _ in range(2):
            imgui.new_frame()
            imgui.begin("insp_opt")
            insp.draw_content()
            imgui.end()
            imgui.render()
    finally:
        imgui.destroy_context(ctx)
