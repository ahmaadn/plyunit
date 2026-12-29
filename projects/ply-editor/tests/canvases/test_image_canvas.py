"""Flow-oriented unit tests for ImageCanvas."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from scripts.canvases.image_canvas.service import ImageCanvas, _truncate_text
from scripts.core import events
from scripts.core.commands.asset_commands import (
    ApplyTexturePropertyCommand,
    SetGridCommand,
)
from scripts.core.commands.region_commands import AddRegionCommand
from scripts.core.models.asset_document import GridParams, ImageDocument
from scripts.core.models.document import DocumentKind
from scripts.core.models.texture_params import TextureParams
from scripts.core.models.ui import StatusType
from tests.conftest import FakeTexture, make_image_canvas


@dataclass
class _RegionStub:
    texture_id: str
    source_rect: tuple[float, float, float, float]


@dataclass
class _FakeViewportRect:
    x: float = 0.0
    y: float = 0.0
    width: float = 800.0
    height: float = 600.0


class _FakeUI:
    def __init__(self) -> None:
        self.font = SimpleNamespace(region_name_size=10)
        self.spacing = SimpleNamespace(region_name_padding=2)

    def color_u8(self, theme: str, token: str) -> tuple[int, int, int, int]:
        _ = (theme, token)
        return (100, 120, 140, 220)


def _make_doc(
    tmp_path: Path,
    *,
    asset_type: str = "spritesheet",
    regions: list[_RegionStub] | None = None,
    texture: FakeTexture | None = None,
    grid: GridParams | None = None,
) -> ImageDocument:
    doc = ImageDocument(
        kind=DocumentKind.IMAGE,
        asset_id="hero_sheet",
        image_path=tmp_path / "hero_sheet.png",
        asset_type=asset_type,  # type: ignore[arg-type]
        texture_property=TextureParams(),
        grid=grid
        if grid is not None
        else GridParams(cell_width=32, cell_height=32, spacing_x=2, spacing_y=2),
        _regions=regions if regions is not None else [],
    )
    if texture is not None:
        doc.bind_textures(texture, doc._regions)
    return doc


def _setup_canvas(
    doc: ImageDocument | None,
    *,
    texture: FakeTexture | None = None,
    vp_rect: _FakeViewportRect | None = None,
) -> tuple[ImageCanvas, MagicMock, MagicMock, MagicMock, MagicMock, MagicMock, MagicMock]:
    project = MagicMock()
    project.workspace.active = doc
    project.global_.ui = _FakeUI()
    project.global_.theme = "dark"

    history = MagicMock()
    camera = MagicMock()
    camera.effective_zoom.return_value = 2.0
    camera.screen_to_world.return_value = (16.0, 16.0)
    camera.world_to_screen.side_effect = lambda x, y: (x * 2.0, y * 2.0)

    bus = MagicMock()
    assets = MagicMock()
    assets.try_get_asset.return_value = texture

    input_svc = MagicMock()
    input_svc.is_down.return_value = False

    mouse = MagicMock()
    mouse.position = (32.0, 32.0)
    mouse.is_pressed.return_value = False
    mouse.is_down.return_value = False
    mouse.get_wheel_move.return_value = 0.0
    mouse.movement = (0.0, 0.0)

    viewport = MagicMock()
    viewport.viewport = vp_rect if vp_rect is not None else _FakeViewportRect()

    overlay = MagicMock()
    overlay.is_interacting = False

    canvas = make_image_canvas(
        region_overlay=overlay,
        project=project,
        history=history,
        camera=camera,
        bus=bus,
        assets=assets,
        input_svc=input_svc,
        mouse=mouse,
        viewport=viewport,
    )
    return canvas, project, history, camera, bus, assets, overlay


def test_truncate_text_handles_empty_fit_and_ellipsis() -> None:
    with patch(
        "scripts.canvases.image_canvas.service.pr", new=MagicMock()
    ) as mock_pr:
        mock_pr.measure_text.side_effect = lambda text, _sz: len(text) * 6

        assert _truncate_text("", 100.0, 12) == ""
        assert _truncate_text("abc", 0.0, 12) == ""
        assert _truncate_text("hello", 50.0, 12) == "hello"
        # "hello_world" (66px) trimmed to fit <= 40px
        result = _truncate_text("hello_world", 40.0, 12)
        assert result.endswith("...")
        assert len(result) * 6 <= 40.0
        assert _truncate_text("hello", 10.0, 12) == ""


def test_set_active_disable_and_reset_lifecycle(tmp_path: Path) -> None:
    canvas, _, _, _, bus, assets, _ = _setup_canvas(_make_doc(tmp_path))

    canvas.set_active()
    canvas.set_active()
    assert bus.subscribe.call_count == 6
    subscribed = {c.args[0] for c in bus.subscribe.call_args_list}
    assert subscribed == {
        events.ASSET_GRID_CHANGE_REQUESTED,
        events.ASSET_FIT_REQUESTED,
        events.REGION_SELECTED,
        events.ASSET_TEXTURE_PREVIEW_REQUESTED,
        events.ASSET_TEXTURE_PREVIEW_CLEARED,
        events.ASSET_TEXTURE_APPLY_REQUESTED,
    }

    canvas._panning = True
    canvas.reset()
    assert not canvas._panning

    canvas._preview_texture = FakeTexture()  # type: ignore[assignment]
    canvas.disable()
    canvas.disable()
    assert bus.unsubscribe.call_count == 6
    assets.unload_preview_texture.assert_called_once()


def test_update_overlay_enable_and_pick_flows(tmp_path: Path) -> None:
    tex = FakeTexture(width=128, height=128)
    doc = _make_doc(tmp_path, texture=tex)
    canvas, _, history, camera, _, _, overlay = _setup_canvas(doc, texture=tex)

    # Active doc None -> update returns early
    canvas.project.workspace.active = None
    canvas.update(0.016)
    overlay.update.assert_not_called()

    # Clicking empty spritesheet cell adds a region command
    canvas.project.workspace.active = doc
    canvas.mouse.is_pressed.return_value = True
    camera.screen_to_world.return_value = (10.0, 10.0)
    canvas.update(0.016)
    assert overlay.enabled is True
    overlay.update.assert_called_once_with(0.016)
    history.execute.assert_called_once()
    assert isinstance(history.execute.call_args.args[0], AddRegionCommand)

    # Clicking an existing region selects it without adding
    history.reset_mock()
    doc._regions.append(_RegionStub("r0", (0.0, 0.0, 32.0, 32.0)))
    canvas.update(0.016)
    history.execute.assert_not_called()
    assert doc.selected_region == 0

    # Clicking outside image bounds does nothing
    doc.selected_region = -1
    camera.screen_to_world.return_value = (500.0, 500.0)
    canvas.update(0.016)
    assert doc.selected_region == -1

    # When imgui_wants_mouse is True, overlay disabled and pick skipped
    canvas.imgui_wants_mouse = True
    canvas.update(0.016)
    assert overlay.enabled is False


def test_image_size_and_active_texture_preview_override(tmp_path: Path) -> None:
    tex = FakeTexture(width=64, height=32)
    doc = _make_doc(tmp_path, texture=tex)
    canvas, _, _, _, _, _, _ = _setup_canvas(doc, texture=tex)

    assert canvas.image_size() == (64.0, 32.0)

    # Preview texture overrides asset texture for matching asset_id
    preview = FakeTexture(width=128, height=64)
    canvas._preview_asset_id = doc.asset_id
    canvas._preview_texture = preview  # type: ignore[assignment]
    assert canvas._active_texture() is preview
    assert canvas.image_size() == (128.0, 64.0)

    # Non-positive source rect returns None
    canvas._preview_texture = FakeTexture(source_rect=(0.0, 0.0, 0.0, 32.0))  # type: ignore[assignment]
    assert canvas.image_size() is None

    # No active document returns None
    canvas.project.workspace.active = None
    assert canvas.image_size() is None
    assert canvas._active_texture() is None


def test_render_submit_missing_and_loaded_with_labels(tmp_path: Path) -> None:
    renderer = MagicMock()

    # No doc
    no_doc_canvas, _, _, _, _, _, _ = _setup_canvas(None)
    no_doc_canvas.render_submit(renderer)
    renderer.render_custom.assert_not_called()

    # Missing texture submits _draw_missing_asset
    doc = _make_doc(tmp_path)
    canvas, _, _, _, _, _, _ = _setup_canvas(doc, texture=None)
    canvas.render_submit(renderer)
    renderer.render_sprite.assert_not_called()
    assert renderer.render_custom.call_args.kwargs["draw_func"] == (
        canvas._draw_missing_asset
    )

    # Loaded texture with regions submits sprite + overlay + labels
    renderer.reset_mock()
    tex = FakeTexture(width=128, height=128)
    doc = _make_doc(
        tmp_path,
        texture=tex,
        regions=[
            _RegionStub("walk_0", (0.0, 0.0, 32.0, 32.0)),
            _RegionStub("tiny", (64.0, 0.0, 4.0, 4.0)),
        ],
    )
    doc.selected_region = 0
    canvas, _, _, _, _, _, _ = _setup_canvas(doc, texture=tex)
    canvas.render_submit(renderer)
    renderer.render_sprite.assert_called_once()
    custom_funcs = [c.kwargs["draw_func"] for c in renderer.render_custom.call_args_list]
    assert canvas._draw_overlay in custom_funcs
    assert canvas._draw_region_labels in custom_funcs


def test_draw_callbacks_missing_overlay_grid_and_labels(tmp_path: Path) -> None:
    tex = FakeTexture(width=128, height=128)
    doc = _make_doc(
        tmp_path,
        texture=tex,
        regions=[
            _RegionStub("hero_walk", (0.0, 0.0, 32.0, 32.0)),
            _RegionStub("small_unselected", (64.0, 0.0, 4.0, 4.0)),
            _RegionStub("offscreen", (900.0, 900.0, 32.0, 32.0)),
        ],
    )
    doc.selected_region = 0
    canvas, _, _, _, _, _, _ = _setup_canvas(doc, texture=tex)
    mock_canvas = MagicMock()

    with (
        patch(
            "scripts.canvases.image_canvas.service.pr", new=MagicMock()
        ) as mock_pr,
        patch("scripts.canvases._canvas_input.pr") as mock_input_pr,
    ):
        mock_input_pr.Color.side_effect = lambda r, g, b, a=255: (r, g, b, a)
        mock_pr.Color.side_effect = lambda r, g, b, a=255: (r, g, b, a)
        mock_pr.Rectangle.side_effect = lambda x, y, w, h: (x, y, w, h)
        mock_pr.Vector2.side_effect = lambda x, y: (x, y)
        mock_pr.measure_text.side_effect = lambda text, _sz: len(text) * 7

        canvas._draw_missing_asset(mock_canvas)
        mock_pr.draw_rectangle_rec.assert_called()

        canvas._draw_overlay(mock_canvas)
        # Grid lines + region outlines + border
        assert mock_pr.draw_line_ex.call_count > 0
        assert mock_pr.draw_rectangle_lines_ex.call_count >= 4

        canvas._draw_region_labels(mock_canvas)
        mock_pr.begin_scissor_mode.assert_called_once()
        mock_pr.end_scissor_mode.assert_called_once()
        mock_pr.draw_text.assert_called()


def test_draw_region_labels_selected_outside_small_rect(tmp_path: Path) -> None:
    tex = FakeTexture(width=128, height=128)
    doc = _make_doc(
        tmp_path,
        texture=tex,
        regions=[_RegionStub("very_long_region_name", (10.0, 20.0, 4.0, 4.0))],
    )
    doc.selected_region = 0
    canvas, _, _, _, _, _, _ = _setup_canvas(
        doc, texture=tex, vp_rect=_FakeViewportRect(0.0, 0.0, 0.0, 0.0)
    )

    with (
        patch(
            "scripts.canvases.image_canvas.service.pr", new=MagicMock()
        ) as mock_pr,
        patch("scripts.canvases._canvas_input.pr") as mock_input_pr,
    ):
        mock_input_pr.Color.side_effect = lambda r, g, b, a=255: (r, g, b, a)
        mock_pr.Color.side_effect = lambda r, g, b, a=255: (r, g, b, a)
        mock_pr.measure_text.side_effect = lambda text, _sz: len(text) * 7
        canvas._draw_region_labels(MagicMock())
        # Zero viewport skips scissor mode
        mock_pr.begin_scissor_mode.assert_not_called()
        mock_pr.end_scissor_mode.assert_not_called()


def test_on_grid_change_request_and_region_selected(tmp_path: Path) -> None:
    doc = _make_doc(tmp_path)
    canvas, project, history, _, _, _, _ = _setup_canvas(doc)

    # Same grid -> no-op
    canvas.on_grid_change_request(doc.grid)
    history.execute.assert_not_called()

    # Different grid -> executes SetGridCommand
    new_grid = doc.grid.with_updates(cell_width=64)
    canvas.on_grid_change_request(new_grid)
    history.execute.assert_called_once()
    assert isinstance(history.execute.call_args.args[0], SetGridCommand)

    # Region selected clears error_message and reports status
    doc.error_message = "Bad region"
    canvas.on_region_selected(2)
    assert doc.selected_region == 2
    assert doc.error_message is None
    project.ui.set_status.assert_called_once_with("Bad region", StatusType.ERROR)


def test_texture_preview_update_reupload_error_and_clear(tmp_path: Path) -> None:
    doc = _make_doc(tmp_path)
    canvas, project, _, _, _, assets, _ = _setup_canvas(doc)

    fake_img = MagicMock()
    preview1 = FakeTexture(tex_id=10)
    preview2 = FakeTexture(tex_id=11)
    assets.load_asset_preview_image.return_value = fake_img
    assets.create_preview_texture.side_effect = [preview1, preview2]
    assets.update_preview_params.return_value = preview1

    # Initial preview creates CPU image + preview texture
    p1 = TextureParams(mipmap=False, premultiply_alpha=False)
    canvas.on_texture_preview_request(p1)
    assets.load_asset_preview_image.assert_called_once_with(doc.asset_id)
    assets.create_preview_texture.assert_called_once()
    assert canvas._preview_texture is preview1

    # Filter-only change updates in place without re-upload
    p2 = TextureParams(mipmap=False, premultiply_alpha=False, filter="linear")
    canvas.on_texture_preview_request(p2)
    assets.update_preview_params.assert_called_once()
    assert assets.create_preview_texture.call_count == 1

    # Mipmap change triggers re-upload and unloads old preview
    p3 = TextureParams(mipmap=True, premultiply_alpha=False)
    canvas.on_texture_preview_request(p3)
    assert assets.create_preview_texture.call_count == 2
    assets.unload_preview_texture.assert_called_once_with(preview1)
    assert canvas._preview_texture is preview2

    # Failure sets error status
    assets.create_preview_texture.side_effect = RuntimeError("decode failed")
    p4 = TextureParams(mipmap=True, premultiply_alpha=True)
    canvas.on_texture_preview_request(p4)
    project.ui.set_status.assert_called()
    assert project.ui.set_status.call_args.args[1] == StatusType.ERROR

    # Clear unloads both texture and CPU image, tolerating image unload errors
    fake_img.unload.side_effect = RuntimeError("already freed")
    canvas.clear_preview()
    assert canvas._preview_texture is None
    assert canvas._preview_source_image is None
    assert canvas._preview_asset_id is None
    assert canvas._preview_prop is None


def test_texture_apply_request_success_and_error(tmp_path: Path) -> None:
    doc = _make_doc(tmp_path)
    canvas, project, history, _, _, assets, _ = _setup_canvas(doc)
    canvas._preview_texture = FakeTexture()  # type: ignore[assignment]
    canvas._panning = True

    new_params = TextureParams(mipmap=True)
    canvas.on_texture_apply_request(new_params)
    history.execute.assert_called_once()
    assert isinstance(history.execute.call_args.args[0], ApplyTexturePropertyCommand)
    assets.unload_preview_texture.assert_called_once()
    assert not canvas._panning
    project.ui.set_status.assert_called_once()

    # Error path sets ERROR status
    project.ui.reset_mock()
    history.execute.side_effect = RuntimeError("reload boom")
    canvas.on_texture_apply_request(new_params)
    project.ui.set_status.assert_called_once()
    assert project.ui.set_status.call_args.args[1] == StatusType.ERROR


def test_fit_asset_loaded_and_missing_texture_bug(tmp_path: Path) -> None:
    # Loaded texture fits to source_rect
    tex = FakeTexture(width=256, height=128)
    doc = _make_doc(tmp_path, texture=tex)
    canvas, _, _, camera, _, _, _ = _setup_canvas(doc, texture=tex)
    canvas.fit_asset()
    camera.fit_to_rect.assert_called_once_with((0.0, 0.0, 256.0, 128.0), (800.0, 600.0))

    # No document -> no-op
    camera.reset_mock()
    canvas.project.workspace.active = None
    canvas.fit_asset()
    camera.fit_to_rect.assert_not_called()

    # Missing texture (doc.texture_data is None and no preview/fallback) is a safe no-op
    missing_doc = _make_doc(tmp_path, texture=None)
    canvas.project.workspace.active = missing_doc
    canvas.assets.try_get_asset.return_value = None
    canvas.clear_preview()
    camera.reset_mock()
    canvas.fit_asset()
    camera.fit_to_rect.assert_not_called()
