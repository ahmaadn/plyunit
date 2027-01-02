"""Unit tests for editor metadata models and ProjectService metadata storage."""

from __future__ import annotations

import sys
from pathlib import Path

EDITOR_ROOT = Path(__file__).resolve().parents[2]
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core import limits  # noqa: E402
from scripts.core.models.asset_document import GridParams  # noqa: E402
from scripts.core.models.metadata import (  # noqa: E402
    AnimationMetadata,
    MetadataEnvelope,
    grid_params_from_metadata_dict,
    grid_params_to_metadata_dict,
    metadata_file_path,
    resolve_target_key,
)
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


def test_target_key_and_metadata_path_reject_escape(tmp_path: Path) -> None:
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
    resolved = metadata_file_path(proj_dir, "animation", "data/animations/hand.json")
    assert resolved == (
        proj_dir / "metadata" / "animations" / "data" / "animations" / "hand.json"
    ).resolve()

    assert metadata_file_path(proj_dir, "animation", "../escape.json") is None
    assert metadata_file_path(proj_dir, "animation", "/abs/path.json") is None
    assert metadata_file_path(proj_dir, "animation", "C:/win/path.json") is None
    assert metadata_file_path(proj_dir, "animation", "") is None


def test_project_service_animation_metadata_persistence_and_migration(
    tmp_path: Path,
) -> None:
    proj_root = tmp_path / "my_game"
    proj_root.mkdir()
    anim_path = proj_root / "data" / "animations" / "player" / "hand-animations.json"
    anim_path.parent.mkdir(parents=True)
    anim_path.write_text("{}", encoding="utf-8")

    svc = ProjectService(global_config_path=tmp_path / "settings.json")
    svc.open_project(proj_root)

    grid = GridParams(cell_width=16, cell_height=16, spacing_x=2, width=96, height=16)
    assert svc.set_animation_asset_grid(
        anim_path, "front_arm_flash_burst", grid, session_id="s1"
    ) is True
    assert svc.dirty is False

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

    env = svc.load_metadata_envelope(
        "animation", "data/animations/player/hand-animations.json"
    )
    assert env is not None
    assert env.schema_version == limits.METADATA_SCHEMA_VERSION
    assert env.kind == "animation"
    assert env.target == "data/animations/player/hand-animations.json"
    assert "width" not in env.data["asset_grids"]["front_arm_flash_burst"]

    # Reopening clears cache and reloads persisted state from disk
    svc.close_project()
    svc.open_project(proj_root)
    loaded = svc.get_animation_asset_grid(
        anim_path, "front_arm_flash_burst", session_id="s1"
    )
    assert loaded is not None
    assert loaded.cell_width == 16
    assert loaded.spacing_x == 2
    assert loaded.width == 0

    # Corrupt file backs up to .bak and falls back cleanly
    meta_file.write_text("{corrupt", encoding="utf-8")
    svc.close_project()
    svc.open_project(proj_root)
    assert (
        svc.get_animation_asset_grid(
            anim_path, "front_arm_flash_burst", session_id="s1"
        )
        is None
    )
    assert meta_file.with_suffix(".json.bak").is_file()

    # Unsaved document keeps metadata in memory, then migrates on Save As
    unsaved_grid = GridParams(cell_width=20, cell_height=20)
    assert (
        svc.set_animation_asset_grid(
            None, "hero_sheet", unsaved_grid, session_id="unsaved-42"
        )
        is False
    )
    saved_as = proj_root / "data" / "animations" / "hero.json"
    assert (
        svc.migrate_animation_metadata(None, saved_as, session_id="unsaved-42")
        is True
    )
    migrated = svc.get_animation_asset_grid(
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
        svc.set_animation_asset_grid(
            outside, "ext_sheet", GridParams(cell_width=8, cell_height=8), session_id="ext"
        )
        is False
    )
    cached_ext = svc.get_animation_asset_grid(outside, "ext_sheet", session_id="ext")
    assert cached_ext is not None
    assert cached_ext.cell_width == 8
