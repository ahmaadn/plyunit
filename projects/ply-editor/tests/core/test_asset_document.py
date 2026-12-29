"""Tests for GridParams and ImageDocument flows and sidecar JSON serialization."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest.mock import patch

from scripts.core.models.asset_document import GridParams, ImageDocument
from scripts.core.models.document import DocumentKind
from scripts.core.models.texture_params import TextureParams


@dataclass(slots=True)
class FakeTextureHandle:
    """Minimal texture handle implementing TextureHandlePort."""

    texture_id: str
    source_rect: tuple[float, float, float, float]
    parent_id: str | None = None

    def derive(
        self,
        *,
        texture_id: str,
        parent_id: str,
        source_rect: tuple[float, float, float, float],
    ) -> FakeTextureHandle:
        return FakeTextureHandle(
            texture_id=texture_id,
            parent_id=parent_id,
            source_rect=source_rect,
        )


def _make_image_doc(
    tmp_path: Path,
    *,
    name: str = "hero.png",
    asset_id: str = "hero",
    asset_type: str = "image",
    size: tuple[float, float] = (64.0, 32.0),
) -> ImageDocument:
    img_path = tmp_path / name
    img_path.write_bytes(b"")
    doc = ImageDocument(
        kind=DocumentKind.IMAGE,
        asset_id=asset_id,
        image_path=img_path.resolve(),
        texture_property=TextureParams(),
        asset_type=asset_type,  # type: ignore[arg-type]
    )
    tex = FakeTextureHandle(
        texture_id=asset_id,
        source_rect=(0.0, 0.0, size[0], size[1]),
    )
    doc.bind_textures(tex, [])
    return doc


def test_grid_params_steps_offsets_and_cell_math() -> None:
    grid = GridParams(
        cell_width=16,
        cell_height=16,
        offset_x=-4,
        offset_y=20,
        spacing_x=2,
        spacing_y=4,
        margin_x=2,
        margin_y=2,
        width=64,
        height=64,
    )
    assert grid.step_x == 18
    assert grid.step_y == 20
    assert grid.eff_offset_x == 14
    assert grid.eff_offset_y == 0

    # Zero/negative cell+spacing clamps step to 1
    tiny = GridParams(cell_width=0, cell_height=-5, spacing_x=0, spacing_y=0)
    assert tiny.step_x == 1
    assert tiny.step_y == 1

    # cell_rect matches margin + eff_offset + col*step
    rect = grid.cell_rect(1, 2)
    assert rect == (2 + 14 + 18.0, 2 + 0 + 40.0, 16.0, 16.0)

    # Inside cell (0, 0): starts at (16, 2), ends at (32, 18)
    assert grid.cell_at(16, 2) == (0, 0)
    assert grid.cell_at(31.9, 17.9) == (0, 0)
    # Before origin (rel_x < 0 or rel_y < 0)
    assert grid.cell_at(10, 5) is None
    assert grid.cell_at(20, 1) is None
    # Inside spacing gap
    assert grid.cell_at(33, 5) is None
    # Partial cell extending past width - margin_x (62)
    grid_partial = GridParams(cell_width=16, cell_height=16, width=24, height=24)
    assert grid_partial.cell_at(2, 2) == (0, 0)
    assert grid_partial.cell_at(18, 2) is None


def test_grid_params_snap_updates_and_dict_roundtrip() -> None:
    grid = GridParams(cell_width=16, cell_height=12, offset_x=2, offset_y=4, snap=True)
    assert grid.snap_value(17.0, axis="x") == 18.0
    assert grid.snap_value(15.0, axis="y") == 16.0

    no_snap = grid.with_updates(snap=False, cell_width=32)
    assert no_snap.snap is False
    assert no_snap.cell_width == 32
    assert no_snap.cell_height == 12
    assert no_snap.snap_value(17.3, axis="x") == 17.3

    raw = grid.to_dict()
    assert raw["cell_width"] == 16
    assert raw["snap"] is True

    parsed = GridParams.from_dict(raw)
    assert parsed.cell_width == 16
    assert parsed.cell_height == 12
    assert parsed.offset_x == 2
    assert parsed.offset_y == 4

    # Legacy alias keys and invalid inputs
    legacy = GridParams.from_dict({"frame_width": 24, "frame_height": "32", "snap": 0})
    assert legacy.cell_width == 24
    assert legacy.cell_height == 32
    assert legacy.snap is False

    # Non-dict returns defaults
    assert GridParams.from_dict("not-a-dict") == GridParams()

    # Invalid value for primary key falls back to alias and allows negative offset
    invalid = GridParams.from_dict({"cell_width": "bad", "frame_width": 48, "offset_x": -5})
    assert invalid.cell_width == 48
    assert invalid.offset_x == -5


def test_image_document_save_uses_relative_image_path_and_omits_config_path(
    tmp_path: Path,
) -> None:
    assets_root = tmp_path / "data"
    bg_dir = assets_root / "background"
    bg_dir.mkdir(parents=True)
    img_path = bg_dir / "background 2.png"
    img_path.write_bytes(b"")

    doc = ImageDocument(
        kind=DocumentKind.IMAGE,
        asset_id="background/Background_2",
        image_path=img_path.resolve(),
        texture_property=TextureParams(),
    )
    saved = doc.save(base_dir=assets_root)
    data = json.loads(saved.read_text(encoding="utf-8"))

    assert data["image_path"] == "background/background 2.png"
    assert "config_path" not in data
    assert not doc.dirty
    assert doc.is_created is True
    assert doc.title == "background 2.png"
    assert doc.path == img_path.resolve()


def test_image_document_save_falls_back_to_sidecar_relative_without_base_dir(
    tmp_path: Path,
) -> None:
    img_path = tmp_path / "hero.png"
    img_path.write_bytes(b"")

    doc = ImageDocument(
        kind=DocumentKind.IMAGE,
        asset_id="hero",
        image_path=img_path.resolve(),
        texture_property=TextureParams(),
    )
    saved = doc.save()
    data = json.loads(saved.read_text(encoding="utf-8"))

    assert data["image_path"] == "hero.png"
    assert "config_path" not in data


def test_image_document_save_collision_external_path_and_failure(
    tmp_path: Path,
) -> None:
    img_dir = tmp_path / "imgs"
    img_dir.mkdir()
    img_path = img_dir / "hero.png"
    img_path.write_bytes(b"")
    # Pre-existing sidecar forces hero(1).json
    (img_dir / "hero.json").write_text("{}", encoding="utf-8")

    doc = _make_image_doc(img_dir, name="hero.png")
    doc.add_region_at_cell(0, 0)
    saved = doc.save(base_dir=tmp_path / "other_root")
    assert saved.name == "hero(1).json"
    data = json.loads(saved.read_text(encoding="utf-8"))
    assert data["type"] == "spritesheet"
    assert "hero_0_0" in data["regions"]

    # Force config_path in unrelated dir so _serialize_image_path returns absolute POSIX
    doc.config_path = tmp_path / "elsewhere" / "custom.json"
    doc.config_path.parent.mkdir()
    saved_else = doc.save(base_dir=tmp_path / "other_root")
    assert json.loads(saved_else.read_text(encoding="utf-8"))["image_path"] == (
        doc.image_path.as_posix()
    )

    # Atomic write failure keeps document dirty and sets error_message
    with patch(
        "scripts.core.models.asset_document.write_json_atomic", return_value=False
    ):
        doc.save()
    assert doc.dirty is True
    assert doc.error_message is not None


def test_image_document_region_lifecycle_and_grid_updates(tmp_path: Path) -> None:
    doc = _make_image_doc(tmp_path, size=(64.0, 32.0))
    assert doc.grid.width == 64
    assert doc.grid.height == 32
    assert doc.is_spritesheet is False
    assert doc.texture_data is not None

    # Asset type validation
    assert doc.set_asset_type("image") is False
    assert doc.set_asset_type("invalid") is False  # type: ignore[arg-type]
    assert doc.set_asset_type("spritesheet") is True
    assert doc.dirty is True

    # Grid update no-op vs change
    doc.clear_dirty()
    assert doc.set_grid(GridParams(width=64, height=32)) is False
    assert doc.update_grid(cell_width=32, snap=False) is True
    assert doc.grid.cell_width == 32
    assert doc.grid.snap is False
    assert doc.dirty is True

    # Add region promotes to spritesheet and deduplicates by rect
    doc.set_asset_type("image")
    idx0 = doc.add_region_at_cell(0, 0)
    assert idx0 == 0
    assert doc.is_spritesheet is True
    assert doc.add_region_at_cell(0, 0) == 0

    idx1 = doc.add_region_at_cell(1, 0)
    assert idx1 == 1
    assert doc.region_at(10, 10) == 0
    assert doc.region_at(40, 10) == 1
    assert doc.region_at(200, 200) == -1

    # Unique region names
    assert doc.unique_region_name("hero_0_0") == "hero_0_0_2"
    doc.regions.append(
        doc.texture_data.derive(
            texture_id="hero_0_0_2",
            parent_id=doc.asset_id,
            source_rect=(0.0, 0.0, 1.0, 1.0),
        )
    )
    assert doc.unique_region_name("hero_0_0") == "hero_0_0_3"

    # set_region_rect bounds & no-op
    assert doc.set_region_rect(-1, (0.0, 0.0, 8.0, 8.0)) is False
    assert doc.set_region_rect(0, doc.regions[0].source_rect) is False
    assert doc.set_region_rect(0, (4.0, 4.0, 16.0, 16.0)) is True
    assert doc.regions[0].source_rect == (4.0, 4.0, 16.0, 16.0)

    # rename_region validation
    assert doc.rename_region(0, "   ") is False
    assert doc.rename_region(99, "valid") is False
    assert doc.rename_region(0, "hero_0_0") is False
    assert doc.rename_region(0, "hero_1_0") is False
    assert doc.rename_region(0, " idle ") is True
    assert doc.regions[0].texture_id == "idle"

    # remove_region & insert_region (undo flow)
    assert doc.remove_region(-1) is None
    removed = doc.remove_region(0)
    assert removed is not None
    assert removed.texture_id == "idle"
    doc.insert_region(0, removed)
    assert doc.regions[0].texture_id == "idle"

    # set_display_name
    assert doc.set_display_name("   ") is False
    assert doc.set_display_name("Hero") is True
    assert doc.set_display_name("Hero") is False
    assert doc.asset_name == "Hero"

    # apply_texture_property re-derives regions and updates grid size
    new_tex = FakeTextureHandle(texture_id="hero", source_rect=(0.0, 0.0, 128.0, 64.0))
    new_params = TextureParams()
    doc.apply_texture_property(new_params, new_tex)
    assert doc.grid.width == 128
    assert doc.grid.height == 64
    assert doc.regions[0].texture_id == "idle"
    assert doc.texture_property is not new_params


def test_image_document_image_size_edge_cases(tmp_path: Path) -> None:
    img_path = tmp_path / "empty.png"
    img_path.write_bytes(b"")
    doc = ImageDocument(
        kind=DocumentKind.IMAGE,
        asset_id="empty",
        image_path=img_path.resolve(),
        texture_property=TextureParams(),
    )
    assert doc.image_size() is None

    doc.bind_textures(FakeTextureHandle("empty", (0.0, 0.0, 0.0, 10.0)), [])
    assert doc.image_size() is None

    class BadTexture:
        pass

    bad: Any = BadTexture()
    doc.bind_textures(bad, [])
    assert doc.image_size() is None
