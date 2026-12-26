"""Tests for ImageDocument sidecar JSON serialization."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.core.models.asset_document import ImageDocument
from scripts.core.models.document import DocumentKind
from scripts.core.models.texture_params import TextureParams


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
