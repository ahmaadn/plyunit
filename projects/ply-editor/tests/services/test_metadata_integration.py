"""Integration tests for MetadataService with DocumentService and ImageCanvas."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

EDITOR_ROOT = Path(__file__).resolve().parents[2]
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

import plyunit  # noqa: E402
from scripts.core.models.asset_document import GridParams, ImageDocument  # noqa: E402
from scripts.core.models.document import CameraState, DocumentKind  # noqa: E402
from scripts.core.models.map_document import MapDocument, TilesetEntryModel  # noqa: E402
from scripts.core.models.metadatas import GridToggles  # noqa: E402
from scripts.core.models.texture_params import TextureParams  # noqa: E402
from scripts.services.metadata import MetadataService  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402
from scripts.utils.map_io import bake_and_write_map, build_raw_map_dict  # noqa: E402
from tests.conftest import (  # noqa: E402
    FakeTexture,
    make_document_service,
    make_image_canvas,
)


def test_open_map_restores_saved_metadata_and_skips_fit_map(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    proj.open_project(tmp_path)
    meta = MetadataService(project=proj)
    map_path = tmp_path / "maps" / "arena.json"
    map_path.parent.mkdir(parents=True)
    seed_doc = MapDocument.new_empty(path=map_path)
    seed_doc.tilesets[2] = TilesetEntryModel(gid=2, asset_id="wall")
    bake_and_write_map(build_raw_map_dict(seed_doc), map_path)

    meta.update_map_camera(
        map_path,
        CameraState(x=120.0, y=64.0, zoom=3.0),
        session_id="seed",
        immediate=True,
    )
    meta.update_map_state(
        map_path,
        session_id="seed",
        grid=GridToggles(tile=False, chunk=True, collision=True),
        active_tool="rect",
        snap_enabled=False,
        physics_snap_px=0,
        selected_tileset_gid=2,
        inspector_context="tile",
        map_assets_visible=False,
        map_assets_thumb_size=80.0,
    )

    map_canvas = MagicMock()
    map_canvas.editor_state = SimpleNamespace(
        active_tool="paint", snap_enabled=True, physics_snap_px=1
    )
    docs = make_document_service(
        project=proj,
        metadata=meta,
        bus=plyunit.EventBus(),
        map_canvas=map_canvas,
    )
    assert docs.on_open_map(map_path) is True
    doc = proj.workspace.active
    assert isinstance(doc, MapDocument)
    map_canvas.fit_map.assert_not_called()
    assert doc.camera == CameraState(x=120.0, y=64.0, zoom=3.0)
    assert doc.grid.tile is False
    assert doc.grid.collision is True
    assert doc.active_gid == 2
    assert doc.inspector_context == "tile"
    assert doc.map_assets_visible is False
    assert doc.map_assets_thumb_size == 80.0
    assert map_canvas.editor_state.active_tool == "rect"
    assert map_canvas.editor_state.snap_enabled is False
    assert map_canvas.editor_state.physics_snap_px == 0

    # Save As migrates map metadata to the new path
    copy_path = tmp_path / "maps" / "arena_copy.json"
    with patch(
        "scripts.services.documents.service.ask_save_json", return_value=copy_path
    ):
        assert docs.save_active_as() is True
    meta.clear_caches()
    migrated = meta.load_map(copy_path, session_id="after")
    assert migrated.camera == CameraState(x=120.0, y=64.0, zoom=3.0)
    assert migrated.active_tool == "rect"
    assert migrated.selected_tileset_gid == 2


def test_open_asset_restores_metadata_without_dirtying_and_gates_overlay(
    tmp_path: Path,
) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    proj.open_project(tmp_path)
    meta = MetadataService(project=proj)
    img_path = tmp_path / "sprites" / "hero.png"
    img_path.parent.mkdir(parents=True)
    img_path.write_bytes(b"png")

    r0 = FakeTexture(width=32, height=32, source_rect=(0.0, 0.0, 16.0, 16.0))
    r0.texture_id = "idle_0"  # type: ignore[attr-defined]
    r1 = FakeTexture(width=32, height=32, source_rect=(16.0, 0.0, 16.0, 16.0))
    r1.texture_id = "run_0"  # type: ignore[attr-defined]
    base_tex = FakeTexture(width=32, height=32, source_rect=(0.0, 0.0, 32.0, 32.0))

    doc = ImageDocument(
        kind=DocumentKind.IMAGE,
        asset_id="hero",
        asset_type="spritesheet",
        image_path=img_path,
        texture_property=TextureParams(),
    )
    doc.bind_textures(base_tex, [r0, r1])

    assets = MagicMock()
    assets.get_config_for.return_value = {"id": "hero"}
    assets.build_image_document.return_value = doc

    meta.update_asset_camera(
        img_path,
        CameraState(x=10.0, y=12.0, zoom=4.0),
        session_id="seed",
        immediate=True,
    )
    meta.update_asset_state(
        img_path,
        session_id="seed",
        grid=GridParams(cell_width=8, cell_height=8, snap=False),
        show_grid=False,
        show_region_labels=False,
        selected_region_name="run_0",
    )

    image_canvas = MagicMock()
    docs = make_document_service(
        project=proj,
        metadata=meta,
        assets=assets,
        bus=plyunit.EventBus(),
        image_canvas=image_canvas,
    )
    assert docs.on_open_asset_request("hero") is True
    assert doc.dirty is False
    image_canvas.fit_asset.assert_not_called()
    assert doc.camera == CameraState(x=10.0, y=12.0, zoom=4.0)
    assert doc.grid.cell_width == 8
    assert doc.grid.width == 32
    assert doc.grid.height == 32
    assert doc.show_grid is False
    assert doc.show_region_labels is False
    assert doc.selected_region == 1

    # ImageCanvas respects show_grid & show_region_labels toggles
    real_assets = MagicMock()
    real_assets.try_get_asset.return_value = base_tex
    cam = MagicMock()
    cam.effective_zoom.return_value = 2.0
    canvas = make_image_canvas(
        project=proj,
        metadata=meta,
        assets=real_assets,
        camera=cam,
    )
    renderer = MagicMock()
    canvas.render_submit(renderer)
    # Only world overlay submitted (no ui region labels when show_region_labels=False)
    assert renderer.render_custom.call_count == 1
    doc.show_region_labels = True
    renderer.reset_mock()
    canvas.render_submit(renderer)
    assert renderer.render_custom.call_count == 2

    with patch("scripts.canvases.image_canvas.service.pr") as mock_pr:
        mock_pr.Rectangle.side_effect = lambda x, y, w, h: (x, y, w, h)
        mock_pr.Color.side_effect = lambda r, g, b, a=255: (r, g, b, a)
        with patch.object(canvas, "_draw_grid") as draw_grid_spy:
            canvas._draw_overlay(MagicMock())
            draw_grid_spy.assert_not_called()
            doc.show_grid = True
            canvas._draw_overlay(MagicMock())
            draw_grid_spy.assert_called_once()
