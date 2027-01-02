"""Unit and headless ImGui tests for GridFramePickerModal and AssetPickerModal."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

from imgui_bundle import imgui

EDITOR_ROOT = Path(__file__).resolve().parents[3]
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.models.asset_document import GridParams  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402
from scripts.ui.modals.asset_picker import AssetPickerModal  # noqa: E402
from scripts.ui.modals.grid_frame_picker import (  # noqa: E402
    MAX_RENDERED_GRID_CELLS,
    GridFramePickerModal,
    apply_cols_rows,
    cell_from_full_rect,
    cell_to_full_rect,
    compute_grid_fit_zoom,
    extend_unique_cells,
    grid_dimensions,
    prune_invalid_cells,
    resolve_asset_base_rect,
)
from tests.conftest import FakeTexture  # noqa: E402


def _new_ctx():
    ctx = imgui.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(1280.0, 800.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    io.fonts.add_font_default()
    return ctx


def test_grid_picker_geometry_helpers() -> None:
    standalone = FakeTexture(width=96, height=16)
    assert resolve_asset_base_rect(standalone) == (0, 0, 96, 16)

    region = FakeTexture(width=256, height=128, source_rect=(32.0, 16.0, 64.0, 32.0))
    assert resolve_asset_base_rect(region) == (32, 16, 64, 32)

    grid = GridParams(
        cell_width=16,
        cell_height=16,
        offset_x=0,
        offset_y=0,
        spacing_x=0,
        spacing_y=0,
        margin_x=0,
        margin_y=0,
        width=96,
        height=16,
    )
    assert grid_dimensions(grid) == (6, 1)
    assert cell_to_full_rect(grid, 2, 0, (0, 0, 96, 16)) == (32, 0, 16, 16)
    assert cell_from_full_rect(grid, (32, 0, 16, 16), (0, 0, 96, 16)) == (2, 0)
    assert cell_from_full_rect(grid, (33, 0, 16, 16), (0, 0, 96, 16)) is None
    assert cell_from_full_rect(grid, (0, 0, 32, 16), (0, 0, 96, 16)) is None

    # Region base rect + spacing + margin produces full-texture coordinates
    reg_grid = GridParams(
        cell_width=12,
        cell_height=12,
        offset_x=1,
        offset_y=2,
        spacing_x=4,
        spacing_y=2,
        margin_x=2,
        margin_y=1,
        width=64,
        height=32,
    )
    assert grid_dimensions(reg_grid) == (3, 2)
    assert cell_to_full_rect(reg_grid, 1, 1, (32, 16, 64, 32)) == (51, 33, 12, 12)
    assert cell_from_full_rect(reg_grid, (51, 33, 12, 12), (32, 16, 64, 32)) == (1, 1)

    # Cols x Rows helper computes exact cell sizes and clamps extreme spacing/margin
    computed = apply_cols_rows(grid, 6, 1)
    assert (computed.cell_width, computed.cell_height) == (16, 16)
    extreme = apply_cols_rows(
        GridParams(
            margin_x=100,
            margin_y=100,
            spacing_x=50,
            spacing_y=50,
            width=10,
            height=10,
        ),
        4,
        4,
    )
    assert extreme.cell_width == 1
    assert extreme.cell_height == 1

    # Selection utilities keep click order and drop out-of-bounds cells
    assert prune_invalid_cells([(5, 0), (1, 0), (0, 2)], grid) == [(5, 0), (1, 0)]
    assert extend_unique_cells([(2, 0), (0, 0)], [(0, 0), (1, 0), (3, 0)]) == [
        (2, 0),
        (0, 0),
        (1, 0),
        (3, 0),
    ]
    assert grid_dimensions(GridParams(cell_width=32, cell_height=32, width=16, height=16)) == (0, 0)
    assert 0.5 <= compute_grid_fit_zoom(96, 16, 560.0, 420.0) <= 24.0


def test_asset_picker_grid_frames_button_activation() -> None:
    assets = MagicMock()
    assets.list_texture_ids.return_value = ["sheet_a", "sheet_b"]
    assets.get_texture_sheet_id.return_value = None
    assets.try_get_asset.return_value = FakeTexture(width=96, height=16)

    picker = AssetPickerModal("##ap_grid_test", assets=assets)
    grid_calls: list[str] = []
    confirm_calls: list[list[str]] = []

    def _draw_once() -> None:
        imgui.new_frame()
        picker.draw()
        imgui.end_frame()

    ctx = _new_ctx()
    try:
        # 0 selected -> Grid Frames... disabled and ignored
        picker.open(
            "multi",
            confirm_calls.append,
            on_grid_request=grid_calls.append,
        )
        with patch(
            "scripts.ui.modals.asset_picker.imgui.button",
            side_effect=lambda lbl, *_a, **_kw: "Grid Frames..." in lbl,
        ):
            _draw_once()
        assert grid_calls == []

        # 2 selected -> Grid Frames... disabled and ignored
        picker._selected = ["sheet_a", "sheet_b"]
        with patch(
            "scripts.ui.modals.asset_picker.imgui.button",
            side_effect=lambda lbl, *_a, **_kw: "Grid Frames..." in lbl,
        ):
            _draw_once()
        assert grid_calls == []

        # 1 selected -> Grid Frames... enabled and fires callback cleanly
        picker._selected = ["sheet_a"]
        with patch(
            "scripts.ui.modals.asset_picker.imgui.button",
            side_effect=lambda lbl, *_a, **_kw: "Grid Frames..." in lbl,
        ):
            _draw_once()
        assert grid_calls == ["sheet_a"]
        assert confirm_calls == []
        assert picker._on_confirm is None
        assert picker._on_grid_request is None
    finally:
        imgui.destroy_context(ctx)


def test_grid_frame_picker_modal_multi_and_single_flows(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    assets = MagicMock()
    region_tex = FakeTexture(width=128, height=32, source_rect=(16.0, 0.0, 96.0, 16.0))
    assets.try_get_asset.return_value = region_tex

    modal = GridFramePickerModal("##gfp_test", assets=assets, project=proj)
    results: list[tuple[str, list[tuple[int, int, int, int]], GridParams, float | None]] = []

    def _on_confirm(
        asset_id: str,
        rects: list[tuple[int, int, int, int]],
        grid: GridParams,
        dur: float | None,
    ) -> None:
        results.append((asset_id, rects, grid, dur))

    ctx = _new_ctx()
    try:
        # Multi mode draws region UV bounds and emits full-texture rects on confirm
        modal.open(
            "multi",
            asset_id="player:flash",
            initial_grid=GridParams(cell_width=16, cell_height=16),
            default_duration=0.1,
            on_confirm=_on_confirm,
        )
        modal._selected = [(2, 0), (0, 0)]

        image_uvs: list[tuple[tuple[float, float], tuple[float, float]]] = []
        orig_get_dl = imgui.get_window_draw_list

        class _DrawListSpy:
            def __init__(self, inner) -> None:
                self._inner = inner

            def add_image(self, tex_ref, p_min, p_max, uv0, uv1) -> None:
                image_uvs.append(((uv0.x, uv0.y), (uv1.x, uv1.y)))
                self._inner.add_image(tex_ref, p_min, p_max, uv0, uv1)

            def __getattr__(self, name: str):
                return getattr(self._inner, name)

        with patch(
            "scripts.ui.modals.grid_frame_picker.imgui.get_window_draw_list",
            side_effect=lambda: _DrawListSpy(orig_get_dl()),
        ):
            imgui.new_frame()
            modal.draw()
            imgui.end_frame()

        assert image_uvs
        first_uv0, first_uv1 = image_uvs[0]
        assert abs(first_uv0[0] - (16.0 / 128.0)) < 1e-5
        assert abs(first_uv1[0] - (112.0 / 128.0)) < 1e-5
        assert abs(first_uv1[1] - (16.0 / 32.0)) < 1e-5

        with patch(
            "scripts.ui.modals.grid_frame_picker.imgui.button",
            side_effect=lambda lbl, *_a, **_kw: lbl.startswith("Add "),
        ):
            imgui.new_frame()
            modal.draw()
            imgui.end_frame()

        assert len(results) == 1
        aid, rects, saved_grid, dur = results[0]
        assert aid == "player:flash"
        assert rects == [(48, 0, 16, 16), (16, 0, 16, 16)]
        assert saved_grid.width == 0
        assert saved_grid.height == 0
        assert dur is None

        # Single mode pre-selects matching source_rect cell and confirms Apply Rect
        results.clear()
        modal.open(
            "single",
            asset_id="player:flash",
            initial_grid=GridParams(cell_width=16, cell_height=16),
            initial_source_rect=(32, 0, 16, 16),
            on_confirm=_on_confirm,
        )
        assert modal._selected == [(1, 0)]
        with patch(
            "scripts.ui.modals.grid_frame_picker.imgui.button",
            side_effect=lambda lbl, *_a, **_kw: lbl == "Apply Rect",
        ):
            imgui.new_frame()
            modal.draw()
            imgui.end_frame()
        assert results[0][1] == [(32, 0, 16, 16)]

        # Zero-cell warning and MAX_RENDERED_GRID_CELLS guard render cleanly
        modal.open(
            "multi",
            asset_id="player:flash",
            initial_grid=GridParams(cell_width=256, cell_height=256),
            on_confirm=_on_confirm,
        )
        imgui.new_frame()
        modal.draw()
        imgui.end_frame()

        big_tex = FakeTexture(width=128, height=128)
        assets.try_get_asset.return_value = big_tex
        modal.open(
            "multi",
            asset_id="huge",
            initial_grid=GridParams(cell_width=1, cell_height=1),
            on_confirm=_on_confirm,
        )
        assert 128 * 128 > MAX_RENDERED_GRID_CELLS
        imgui.new_frame()
        modal.draw()
        imgui.end_frame()
    finally:
        imgui.destroy_context(ctx)
