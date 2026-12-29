"""Flow-oriented unit tests for EditorGrid."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from scripts.canvases.map_canvas._grid import (
    _MAX_GRID_LINES,
    EditorGrid,
    _cell_dims,
    _fade_color,
)
from scripts.core import limits


def _fake_color(r: int, g: int, b: int, a: int = 255) -> SimpleNamespace:
    return SimpleNamespace(r=r, g=g, b=b, a=a)


def test_cell_dims_and_fade_color_clamp() -> None:
    assert _cell_dims(16) == (16.0, 16.0)
    assert _cell_dims(0) == (1.0, 1.0)
    assert _cell_dims((32, 16)) == (32.0, 16.0)
    assert _cell_dims((-5, 0)) == (1.0, 1.0)

    with patch("scripts.canvases.map_canvas._grid.pr") as mock_pr:
        mock_pr.Color.side_effect = _fake_color
        assert _fade_color((10, 20, 30, 200), -1.0).a == 0
        assert _fade_color((10, 20, 30, 200), 0.5).a == 100
        assert _fade_color((10, 20, 30, 200), 2.0).a == 200


def test_snap_square_and_non_square() -> None:
    grid = EditorGrid(cell_size=(32, 16))
    assert grid.snap(15.0, 9.0) == (0.0, 16.0)
    assert grid.snap(49.0, 31.0) == (64.0, 32.0)

    sq = EditorGrid(cell_size=10)
    assert sq.snap(-14.0, 26.0) == (-10.0, 30.0)


def test_draw_hidden_returns_early() -> None:
    grid = EditorGrid(visible=False)
    camera = MagicMock()
    with patch("scripts.canvases.map_canvas._grid.pr") as mock_pr:
        grid.draw(camera, (800.0, 600.0))
        mock_pr.draw_line_ex.assert_not_called()


def test_draw_tile_chunk_and_origin_lines() -> None:
    grid = EditorGrid(
        cell_size=(16, 16), chunk_size=4, show_tile=True, show_chunk=True, show_origin=True
    )
    camera = MagicMock()
    camera.effective_zoom.return_value = max(
        limits.GRID_HIDE_ZOOM, limits.CHUNK_GRID_HIDE_ZOOM
    ) + 1.0
    camera.get_view_rect.return_value = (-32.0, -32.0, 32.0, 32.0)

    with patch("scripts.canvases.map_canvas._grid.pr") as mock_pr:
        mock_pr.Color.side_effect = _fake_color
        mock_pr.Vector2.side_effect = lambda x, y: (x, y)
        grid.draw(camera, (800.0, 600.0))

    # Tile: 5 vertical + 5 horizontal = 10; Chunk (64px): 3+3=6; Origin: 2 => 18
    assert mock_pr.draw_line_ex.call_count == 18


def test_draw_degenerate_view_rect_falls_back_to_view_size() -> None:
    grid = EditorGrid(
        cell_size=32, chunk_size=2, show_tile=True, show_chunk=False, show_origin=True
    )
    camera = MagicMock()
    camera.effective_zoom.return_value = 2.0
    camera.pos = (0.0, 0.0)
    camera.get_view_rect.return_value = (10.0, 10.0, 10.0, 10.0)  # degenerate

    with patch("scripts.canvases.map_canvas._grid.pr") as mock_pr:
        mock_pr.Color.side_effect = _fake_color
        mock_pr.Vector2.side_effect = lambda x, y: (x, y)
        grid.draw(camera, (256.0, 256.0))

    # half_w = half_h = 64 -> [-64, 64] at step 32 => 5+5 tile + 2 origin = 12
    assert mock_pr.draw_line_ex.call_count == 12


def test_draw_lines_skips_when_transparent_or_exceeds_max() -> None:
    with patch("scripts.canvases.map_canvas._grid.pr") as mock_pr:
        mock_pr.Vector2.side_effect = lambda x, y: (x, y)
        # Transparent color -> no lines
        EditorGrid._draw_lines(0.0, 0.0, 100.0, 100.0, 16.0, 16.0, 1.0, _fake_color(0, 0, 0, 0))
        mock_pr.draw_line_ex.assert_not_called()

        # Exceeds _MAX_GRID_LINES -> no lines
        huge = float((_MAX_GRID_LINES + 10) * 16)
        EditorGrid._draw_lines(0.0, 0.0, huge, huge, 16.0, 16.0, 1.0, _fake_color(1, 2, 3, 255))
        mock_pr.draw_line_ex.assert_not_called()

        # Invalid step -> no lines
        EditorGrid._draw_lines(0.0, 0.0, 100.0, 100.0, 0.0, 16.0, 1.0, _fake_color(1, 2, 3, 255))
        mock_pr.draw_line_ex.assert_not_called()
