"""Unit tests for editor metadata models and MetadataService storage."""

from __future__ import annotations

import sys
from pathlib import Path

EDITOR_ROOT = Path(__file__).resolve().parents[2]
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core import limits  # noqa: E402
from scripts.core.models.asset_document import GridParams  # noqa: E402
from scripts.core.models.document import CameraState  # noqa: E402
from scripts.core.models.metadatas import (  # noqa: E402
    AnimationMetadata,
    AssetMetadata,
    GridToggles,
    MapMetadata,
    MetadataEnvelope,
    grid_params_from_metadata_dict,
    grid_params_to_metadata_dict,
    metadata_file_path,
    resolve_target_key,
)
from scripts.core.models.project import EditorConfig  # noqa: E402
from scripts.services.metadata import MetadataService  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402


def test_grid_params_metadata_omits_runtime_dimensions() -> None:
    grid = GridParams(
        cell_width=24,
        cell_height=32,
        offset_x=2,
        offset_y=4,
        spacing_x=1,
        spacing_y=3,
        margin_x=5,
        margin_y=6,
        snap=False,
        width=256,
        height=128,
    )
    raw = grid_params_to_metadata_dict(grid)
    assert "width" not in raw
    assert "height" not in raw
    assert raw == {
        "cell_width": 24,
        "cell_height": 32,
        "offset_x": 2,
        "offset_y": 4,
        "spacing_x": 1,
        "spacing_y": 3,
        "margin_x": 5,
        "margin_y": 6,
        "snap": False,
    }
    restored = grid_params_from_metadata_dict(raw)
    assert restored.cell_width == 24
    assert restored.cell_height == 32
    assert restored.offset_x == 2
    assert restored.offset_y == 4
    assert restored.spacing_x == 1
    assert restored.spacing_y == 3
    assert restored.margin_x == 5
    assert restored.margin_y == 6
    assert restored.snap is False
    assert restored.width == 0
    assert restored.height == 0


def test_envelope_and_animation_metadata_preserve_extra_keys() -> None:
    raw = {
        "schema_version": 2,
        "kind": "animation",
        "target": r"data\animations\player\hand.json",
        "future_top": {"enabled": True},
        "data": {
            "asset_grids": {
                "flash": {
                    "cell_width": 16,
                    "cell_height": 16,
                    "offset_x": 0,
                    "offset_y": 0,
                    "spacing_x": 0,
                    "spacing_y": 0,
                    "margin_x": 0,
                    "margin_y": 0,
                    "snap": True,
                }
            },
            "future_nested": [1, 2, 3],
        },
    }
    env = MetadataEnvelope.from_dict(raw, expected_kind="animation")
    assert env.schema_version == 2
    assert env.kind == "animation"
    assert env.target == "data/animations/player/hand.json"
    assert env.extra == {"future_top": {"enabled": True}}

    meta = AnimationMetadata.from_dict(env.data)
    assert "flash" in meta.asset_grids
    assert meta.extra == {"future_nested": [1, 2, 3]}

    roundtrip = MetadataEnvelope(
        kind=env.kind,
        target=env.target,
        data=meta.to_dict(),
        schema_version=env.schema_version,
        extra=env.extra,
    ).to_dict()
    assert roundtrip == {
        "schema_version": 2,
        "kind": "animation",
        "target": "data/animations/player/hand.json",
        "future_top": {"enabled": True},
        "data": {
            "future_nested": [1, 2, 3],
            "asset_grids": {
                "flash": {
                    "cell_width": 16,
                    "cell_height": 16,
                    "offset_x": 0,
                    "offset_y": 0,
                    "spacing_x": 0,
                    "spacing_y": 0,
                    "margin_x": 0,
                    "margin_y": 0,
                    "snap": True,
                }
            },
        },
    }


def test_map_and_asset_metadata_roundtrip_and_clamping() -> None:
    map_raw = {
        "camera": {"x": 120.5, "y": -44.0, "zoom": 3.0},
        "grid": {
            "tile": False,
            "chunk": True,
            "origin": False,
            "collision": True,
            "objects": False,
        },
        "active_layer": "3",
        "active_tool": "rect",
        "snap_enabled": False,
        "physics_snap_px": 0,
        "selected_tileset_gid": 7,
        "inspector_context": "tile",
        "layer_ui": {"3": {"locked": True}},
        "map_assets_visible": False,
        "map_assets_thumb_size": 999.0,
        "future_map": "keep",
    }
    map_meta = MapMetadata.from_dict(map_raw)
    assert map_meta.camera == CameraState(x=120.5, y=-44.0, zoom=3.0)
    assert map_meta.grid == GridToggles(
        tile=False, chunk=True, origin=False, collision=True, objects=False
    )
    assert map_meta.active_layer == "3"
    assert map_meta.active_tool == "rect"
    assert map_meta.snap_enabled is False
    assert map_meta.physics_snap_px == 0
    assert map_meta.selected_tileset_gid == 7
    assert map_meta.inspector_context == "tile"
    assert map_meta.layer_ui == {"3": {"locked": True}}
    assert map_meta.map_assets_visible is False
    assert map_meta.map_assets_thumb_size == 128.0
    assert map_meta.extra == {"future_map": "keep"}
    assert map_meta.is_empty is False
    assert MapMetadata.from_dict(map_meta.to_dict()) == map_meta

    invalid_map = MapMetadata.from_dict(
        {
            "active_tool": "not_a_tool",
            "inspector_context": "bogus",
            "physics_snap_px": -5,
            "selected_tileset_gid": -3,
            "map_assets_thumb_size": True,
        }
    )
    assert invalid_map.active_tool == "paint"
    assert invalid_map.inspector_context == "settings"
    assert invalid_map.physics_snap_px == 0
    assert invalid_map.selected_tileset_gid == 0
    assert invalid_map.map_assets_thumb_size == 52.0

    asset_raw = {
        "camera": {"x": 16.0, "y": 24.0, "zoom": 4.0},
        "grid": {"cell_width": 32, "cell_height": 32, "snap": False},
        "show_grid": False,
        "show_region_labels": False,
        "selected_region_name": "hero_idle_0",
        "future_asset": 42,
    }
    asset_meta = AssetMetadata.from_dict(asset_raw)
    assert asset_meta.camera == CameraState(x=16.0, y=24.0, zoom=4.0)
    assert asset_meta.grid is not None
    assert asset_meta.grid.cell_width == 32
    assert asset_meta.grid.snap is False
    assert asset_meta.show_grid is False
    assert asset_meta.show_region_labels is False
    assert asset_meta.selected_region_name == "hero_idle_0"
    assert asset_meta.extra == {"future_asset": 42}
    assert AssetMetadata.from_dict(asset_meta.to_dict()) == asset_meta


def test_editor_config_strips_legacy_map_keys() -> None:
    cfg = EditorConfig.from_dict(
        {
            "version": 1,
            "last_open": "maps/world.json",
            "camera": {"x": 10, "y": 20, "zoom": 3},
            "grid": {"tile": False},
            "active_layer": "2",
            "map_assets_visible": False,
            "map_assets_thumb_size": 90.0,
            "custom_future_key": "preserve-me",
        }
    )
    out = cfg.to_dict()
    assert out["last_open"] == "maps/world.json"
    assert out["custom_future_key"] == "preserve-me"
    for legacy in (
        "camera",
        "grid",
        "active_layer",
        "map_assets_visible",
        "map_assets_thumb_size",
    ):
        assert legacy not in out


def test_target_key_and_metadata_path_suffix_and_escape(tmp_path: Path) -> None:
    proj_root = tmp_path / "game"
    proj_root.mkdir()
    inside = proj_root / "data" / "animations" / "hand.json"
    inside.parent.mkdir(parents=True)
    inside.write_text("{}", encoding="utf-8")
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")

    assert resolve_target_key(inside, proj_root) == "data/animations/hand.json"
    assert resolve_target_key(outside, proj_root) is None

    proj_dir = proj_root / limits.PROJECT_DIR_NAME
    assert metadata_file_path(proj_dir, "animation", "data/animations/hand.json") == (
        proj_dir / "metadata" / "animations" / "data" / "animations" / "hand.json"
    ).resolve()
    assert metadata_file_path(proj_dir, "map", "data/maps/world.json") == (
        proj_dir / "metadata" / "maps" / "data" / "maps" / "world.json"
    ).resolve()
    # Non-JSON targets append .json
    assert metadata_file_path(proj_dir, "asset", "data/sprites/hero.png") == (
        proj_dir / "metadata" / "assets" / "data" / "sprites" / "hero.png.json"
    ).resolve()
    assert metadata_file_path(proj_dir, "asset", "data/sprites/hero.PNG") == (
        proj_dir / "metadata" / "assets" / "data" / "sprites" / "hero.PNG.json"
    ).resolve()

    assert metadata_file_path(proj_dir, "animation", "../escape.json") is None
    assert metadata_file_path(proj_dir, "animation", "/abs/path.json") is None
    assert metadata_file_path(proj_dir, "animation", "C:/win/path.json") is None
    assert metadata_file_path(proj_dir, "animation", "") is None


def test_metadata_service_animation_persistence_and_migration(
    tmp_path: Path,
) -> None:
    proj_root = tmp_path / "my_game"
    proj_root.mkdir()
    anim_path = proj_root / "data" / "animations" / "player" / "hand-animations.json"
    anim_path.parent.mkdir(parents=True)
    anim_path.write_text("{}", encoding="utf-8")

    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    meta_svc = MetadataService(project=proj)
    proj.open_project(proj_root)

    grid = GridParams(cell_width=16, cell_height=16, spacing_x=2, width=96, height=16)
    assert (
        meta_svc.set_animation_asset_grid(
            anim_path, "front_arm_flash_burst", grid, session_id="s1"
        )
        is True
    )
    assert proj.dirty is False

    meta_file = (
        proj_root
        / ".ply-editor"
        / "metadata"
        / "animations"
        / "data"
        / "animations"
        / "player"
        / "hand-animations.json"
    )
    assert meta_file.is_file()

    env = meta_svc.load_envelope(
        "animation", "data/animations/player/hand-animations.json"
    )
    assert env is not None
    assert env.schema_version == limits.METADATA_SCHEMA_VERSION
    assert env.kind == "animation"
    assert env.target == "data/animations/player/hand-animations.json"
    assert "width" not in env.data["asset_grids"]["front_arm_flash_burst"]

    # Clearing caches reloads persisted state from disk
    proj.close_project()
    meta_svc.clear_caches()
    proj.open_project(proj_root)
    loaded = meta_svc.get_animation_asset_grid(
        anim_path, "front_arm_flash_burst", session_id="s1"
    )
    assert loaded is not None
    assert loaded.cell_width == 16
    assert loaded.spacing_x == 2
    assert loaded.width == 0

    # Corrupt file backs up to .bak and falls back cleanly
    meta_file.write_text("{corrupt", encoding="utf-8")
    proj.close_project()
    meta_svc.clear_caches()
    proj.open_project(proj_root)
    assert (
        meta_svc.get_animation_asset_grid(
            anim_path, "front_arm_flash_burst", session_id="s1"
        )
        is None
    )
    assert meta_file.with_suffix(".json.bak").is_file()

    # Unsaved document keeps metadata in memory, then migrates on Save As
    unsaved_grid = GridParams(cell_width=20, cell_height=20)
    assert (
        meta_svc.set_animation_asset_grid(
            None, "hero_sheet", unsaved_grid, session_id="unsaved-42"
        )
        is False
    )
    saved_as = proj_root / "data" / "animations" / "hero.json"
    assert meta_svc.migrate_animation(None, saved_as, session_id="unsaved-42") is True
    migrated = meta_svc.get_animation_asset_grid(
        saved_as, "hero_sheet", session_id="unsaved-42"
    )
    assert migrated is not None
    assert migrated.cell_width == 20
    assert (
        proj_root
        / ".ply-editor"
        / "metadata"
        / "animations"
        / "data"
        / "animations"
        / "hero.json"
    ).is_file()

    # Out-of-project path stays in memory without writing outside metadata dir
    outside = tmp_path / "external.json"
    assert (
        meta_svc.set_animation_asset_grid(
            outside,
            "ext_sheet",
            GridParams(cell_width=8, cell_height=8),
            session_id="ext",
        )
        is False
    )
    cached_ext = meta_svc.get_animation_asset_grid(
        outside, "ext_sheet", session_id="ext"
    )
    assert cached_ext is not None
    assert cached_ext.cell_width == 8


def test_metadata_service_map_and_asset_debounce_migrate_delete(
    tmp_path: Path,
) -> None:
    proj_root = tmp_path / "game"
    proj_root.mkdir()
    map_path = proj_root / "data" / "maps" / "level1.json"
    map_path.parent.mkdir(parents=True)
    map_path.write_text("{}", encoding="utf-8")
    asset_path = proj_root / "data" / "sprites" / "hero.png"
    asset_path.parent.mkdir(parents=True)
    asset_path.write_bytes(b"png")

    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    meta_svc = MetadataService(project=proj, debounce_seconds=1.0)
    proj.open_project(proj_root)

    # Debounced camera write is held until deadline or flush_all
    assert (
        meta_svc.update_map_camera(
            map_path, CameraState(x=50.0, y=60.0, zoom=2.5), session_id="m1"
        )
        is False
    )
    assert meta_svc.pending_flush_count == 1
    map_meta_file = (
        proj_root / ".ply-editor" / "metadata" / "maps" / "data" / "maps" / "level1.json"
    )
    assert not map_meta_file.exists()
    assert meta_svc.flush_due(now=0.0) == 0
    assert meta_svc.flush_all() == 1
    assert map_meta_file.is_file()

    # Discrete map state writes immediately
    assert (
        meta_svc.update_map_state(
            map_path,
            session_id="m1",
            active_tool="fill",
            snap_enabled=False,
            physics_snap_px=4,
            grid=GridToggles(tile=False, collision=True),
            map_assets_visible=False,
            map_assets_thumb_size=88.0,
        )
        is True
    )
    # Migrate map metadata on Save As
    map_copy = proj_root / "data" / "maps" / "level2.json"
    assert meta_svc.migrate_map(map_path, map_copy, session_id="m1") is True
    meta_svc.clear_caches()
    reloaded_map = meta_svc.load_map(map_copy, session_id="m2")
    assert reloaded_map.camera == CameraState(x=50.0, y=60.0, zoom=2.5)
    assert reloaded_map.active_tool == "fill"
    assert reloaded_map.snap_enabled is False
    assert reloaded_map.physics_snap_px == 4
    assert reloaded_map.grid.tile is False
    assert reloaded_map.grid.collision is True
    assert reloaded_map.map_assets_visible is False
    assert reloaded_map.map_assets_thumb_size == 88.0

    # Delete removes disk file and cache
    assert meta_svc.delete_map(map_path, session_id="m1") is True
    assert not map_meta_file.exists()

    # Asset metadata persists under .png.json
    assert (
        meta_svc.update_asset_state(
            asset_path,
            session_id="a1",
            grid=GridParams(cell_width=24, cell_height=24, width=96, height=48),
            show_grid=False,
            show_region_labels=False,
            selected_region_name="walk_0",
        )
        is True
    )
    assert (
        meta_svc.update_asset_camera(
            asset_path,
            CameraState(x=12.0, y=18.0, zoom=3.5),
            session_id="a1",
            immediate=True,
        )
        is True
    )
    asset_meta_file = (
        proj_root
        / ".ply-editor"
        / "metadata"
        / "assets"
        / "data"
        / "sprites"
        / "hero.png.json"
    )
    assert asset_meta_file.is_file()
    meta_svc.clear_caches()
    reloaded_asset = meta_svc.load_asset(asset_path, session_id="a2")
    assert reloaded_asset.camera == CameraState(x=12.0, y=18.0, zoom=3.5)
    assert reloaded_asset.grid is not None
    assert reloaded_asset.grid.cell_width == 24
    assert reloaded_asset.grid.width == 0
    assert reloaded_asset.show_grid is False
    assert reloaded_asset.show_region_labels is False
    assert reloaded_asset.selected_region_name == "walk_0"
