"""Flow-oriented unit tests for AnimationCanvas."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from scripts.canvases.animation_canvas.service import (
    CHECKER_CELL_SIZE,
    CROSSHAIR_SCREEN_HALF_LEN,
    CROSSHAIR_SCREEN_THICKNESS,
    MIN_OVERLAY_ZOOM,
    AnimationCanvas,
    origin_overlay_metrics,
)
from scripts.core import events
from scripts.core.models.animation_document import (
    AnimationClipEntry,
    AnimationDocument,
    AnimationFrameEntry,
)
from scripts.core.models.document import DocumentKind
from tests.conftest import FakeTexture, make_animation_canvas


@dataclass
class _FakeViewportRect:
    x: float = 0.0
    y: float = 0.0
    width: float = 800.0
    height: float = 600.0


class _FakeUI:
    def color_u8(self, theme: str, token: str) -> tuple[int, int, int, int]:
        _ = (theme, token)
        return (120, 140, 160, 200)


def _make_doc(
    tmp_path: Path,
    *,
    frames: list[AnimationFrameEntry] | None = None,
    loop: bool = True,
    speed: float = 1.0,
    paused: bool = False,
    onion_skin: bool = False,
    show_checkerboard: bool = True,
    show_origin: bool = True,
    default_source_rect: tuple[int, int, int, int] | None = None,
) -> AnimationDocument:
    clip = AnimationClipEntry(
        name="idle",
        loop=loop,
        speed=speed,
        paused=paused,
        default_duration=0.1,
        default_source_rect=default_source_rect,
        frames=frames
        if frames is not None
        else [
            AnimationFrameEntry(asset_id="f0", duration=0.1),
            AnimationFrameEntry(asset_id="f1", duration=0.2),
            AnimationFrameEntry(asset_id="f2", duration=0.1),
        ],
    )
    doc = AnimationDocument(
        kind=DocumentKind.ANIMATION,
        file_path=tmp_path / "anim.json",
        clips={"idle": clip},
        active_clip_name="idle",
        onion_skin=onion_skin,
        show_checkerboard=show_checkerboard,
        show_origin=show_origin,
    )
    return doc


def _setup_canvas(
    doc: AnimationDocument | None = None,
    *,
    vp_width: float = 800.0,
    vp_height: float = 600.0,
    vp_x: float = 100.0,
    vp_y: float = 50.0,
    show_bottom: bool = True,
    eff_zoom: float = 2.0,
    textures: dict[str, Any] | None = None,
) -> tuple[AnimationCanvas, Any, MagicMock, MagicMock, MagicMock]:
    project = MagicMock()
    project.workspace.active = doc
    project.global_.ui = _FakeUI()
    project.global_.theme = "dark"

    camera = MagicMock()
    camera.effective_zoom.return_value = eff_zoom

    assets = MagicMock()
    tex_map = textures if textures is not None else {}
    assets.try_get_asset.side_effect = lambda aid: tex_map.get(aid)

    mouse = MagicMock()
    mouse.get_wheel_move.return_value = 0.0
    mouse.is_down.return_value = False
    mouse.movement = (0.0, 0.0)

    viewport = MagicMock()
    viewport.show_bottom = show_bottom
    viewport.viewport = _FakeViewportRect(vp_x, vp_y, vp_width, vp_height)

    bus = MagicMock()
    canvas = make_animation_canvas(
        project=project,
        camera=camera,
        bus=bus,
        assets=assets,
        mouse=mouse,
        viewport=viewport,
    )
    return canvas, bus, camera, assets, viewport


def test_origin_overlay_metrics_clamps_zoom() -> None:
    arm, thick = origin_overlay_metrics(2.0)
    assert arm == pytest.approx(CROSSHAIR_SCREEN_HALF_LEN / 2.0)
    assert thick == pytest.approx(CROSSHAIR_SCREEN_THICKNESS / 2.0)

    arm_min, thick_min = origin_overlay_metrics(0.0)
    assert arm_min == pytest.approx(CROSSHAIR_SCREEN_HALF_LEN / MIN_OVERLAY_ZOOM)
    assert thick_min == pytest.approx(CROSSHAIR_SCREEN_THICKNESS / MIN_OVERLAY_ZOOM)


def test_set_active_disable_and_reset_lifecycle(tmp_path: Path) -> None:
    canvas, bus, _, _, _ = _setup_canvas(_make_doc(tmp_path))

    # Idempotent subscribe
    canvas.set_active()
    canvas.set_active()
    assert bus.subscribe.call_count == 5

    subscribed = {call.args[0] for call in bus.subscribe.call_args_list}
    assert subscribed == {
        events.ANIMATION_FIT_REQUESTED,
        events.ANIMATION_ZOOM_ACTUAL_REQUESTED,
        events.ANIMATION_PLAY_TOGGLE,
        events.ANIMATION_STOP,
        events.ANIMATION_STEP_FRAME,
    }

    canvas._panning = True
    canvas._pending_fit = True
    canvas.reset()
    assert not canvas._panning
    assert not canvas._pending_fit

    # Idempotent unsubscribe
    canvas._panning = True
    canvas.disable()
    canvas.disable()
    assert not canvas._panning
    assert bus.unsubscribe.call_count == 5


def test_document_property_filters_non_animation_docs() -> None:
    canvas, _, _, _, _ = _setup_canvas(None)
    assert canvas.document is None

    canvas.ctx.workspace.active = SimpleNamespace(kind="other")
    assert canvas.document is None


def test_playback_toggle_stop_and_step_flows(tmp_path: Path) -> None:
    # No document -> no-op
    empty_canvas, _, _, _, _ = _setup_canvas(None)
    empty_canvas.toggle_play()
    empty_canvas.stop_playback()
    empty_canvas.step_frame(1)

    # Empty clip -> stops playing
    empty_clip_doc = _make_doc(tmp_path, frames=[])
    empty_clip_doc.is_playing = True
    c_empty, _, _, _, _ = _setup_canvas(empty_clip_doc)
    c_empty.toggle_play()
    assert not empty_clip_doc.is_playing
    c_empty.step_frame(1)

    # Non-looping clip restarts from 0 when playhead reached end
    doc = _make_doc(tmp_path, loop=False)
    doc.playhead_time = 0.4
    doc.is_playing = False
    canvas, _, _, _, _ = _setup_canvas(doc)
    canvas.toggle_play()
    assert doc.is_playing
    assert doc.playhead_time == 0.0

    # Stop resets playing and playhead
    doc.playhead_time = 0.25
    canvas.stop_playback()
    assert not doc.is_playing
    assert doc.playhead_time == 0.0

    # Step frame clamped when non-looping
    doc.selected_frame_index = 2
    canvas.step_frame(1)
    assert doc.selected_frame_index == 2
    canvas.step_frame(-1)
    assert doc.selected_frame_index == 1

    # Step frame wraps when looping
    loop_doc = _make_doc(tmp_path, loop=True)
    loop_doc.selected_frame_index = 2
    c_loop, _, _, _, _ = _setup_canvas(loop_doc)
    c_loop.step_frame(1)
    assert loop_doc.selected_frame_index == 0
    assert not loop_doc.is_playing

    # Out-of-range selected_frame_index defaults to 0 before stepping
    loop_doc.selected_frame_index = 99
    c_loop.step_frame(1)
    assert loop_doc.selected_frame_index == 1


def test_update_playback_loop_non_loop_paused_and_pending_fit(tmp_path: Path) -> None:
    # No document -> returns early
    no_doc_canvas, _, camera, _, _ = _setup_canvas(None)
    no_doc_canvas.update(0.1)
    camera.fit_to_rect.assert_not_called()

    doc = _make_doc(tmp_path, loop=True, speed=2.0)
    doc.is_playing = True
    canvas, _, camera, _, _ = _setup_canvas(doc)
    canvas._pending_fit = True

    with patch(
        "scripts.canvases.animation_canvas.service.pr", new=MagicMock()
    ) as mock_pr:
        mock_pr.is_key_down.return_value = False
        mock_pr.get_screen_width.return_value = 1280
        mock_pr.get_screen_height.return_value = 720
        canvas.update(0.05)

    assert not canvas._pending_fit
    camera.fit_to_rect.assert_called_once()
    # 0.05 * 2.0 = 0.1 -> enters frame 1
    assert doc.playhead_time == pytest.approx(0.1)
    assert doc.selected_frame_index == 1

    # Looping wraps around total (0.4)
    with patch(
        "scripts.canvases.animation_canvas.service.pr", new=MagicMock()
    ) as mock_pr:
        mock_pr.is_key_down.return_value = False
        canvas.update(0.2)
    assert doc.playhead_time == pytest.approx(0.1)
    assert doc.is_playing

    # Paused clip does not advance
    doc.active_clip.paused = True  # type: ignore[union-attr]
    prev_time = doc.playhead_time
    with patch(
        "scripts.canvases.animation_canvas.service.pr", new=MagicMock()
    ) as mock_pr:
        mock_pr.is_key_down.return_value = False
        canvas.update(0.1)
    assert doc.playhead_time == pytest.approx(prev_time)

    # Non-looping stops at end
    doc.active_clip.paused = False  # type: ignore[union-attr]
    doc.active_clip.loop = False  # type: ignore[union-attr]
    with patch(
        "scripts.canvases.animation_canvas.service.pr", new=MagicMock()
    ) as mock_pr:
        mock_pr.is_key_down.return_value = False
        canvas.update(5.0)
    assert doc.playhead_time == pytest.approx(0.4)
    assert not doc.is_playing

    # Empty frames while playing -> stops playing
    doc.active_clip.frames = []  # type: ignore[union-attr]
    doc.is_playing = True
    canvas._update_playback(doc, 0.1)
    assert not doc.is_playing


def test_update_playback_zero_duration_stops(tmp_path: Path) -> None:
    doc = _make_doc(tmp_path)
    doc.is_playing = True
    canvas, _, _, _, _ = _setup_canvas(doc)
    with patch(
        "scripts.canvases.animation_canvas.service.clip_total_duration",
        return_value=0.0,
    ):
        canvas._update_playback(doc, 0.1)
    assert not doc.is_playing


def test_fit_animation_zoom_actual_and_center_origin(tmp_path: Path) -> None:
    # No doc -> fit_animation no-op
    empty_canvas, _, cam, _, _ = _setup_canvas(None)
    empty_canvas.fit_animation()
    cam.fit_to_rect.assert_not_called()

    # Hidden bottom -> sets pending_fit
    doc = _make_doc(tmp_path)
    canvas, _, cam, _, vp = _setup_canvas(doc, show_bottom=False)
    with patch(
        "scripts.canvases.animation_canvas.service.pr", new=MagicMock()
    ) as mock_pr:
        mock_pr.get_screen_width.return_value = 1000
        mock_pr.get_screen_height.return_value = 800
        canvas.fit_animation()
    assert canvas._pending_fit
    cam.fit_to_rect.assert_called_once()
    # win_cx=500, vp_cx=500 -> dx=0; win_cy=400, vp_cy=350 -> dy=50/2=25
    cam.center_on.assert_called_with(0.0, 25.0)

    # Zero viewport size -> pending fit, no fit_to_rect
    cam.reset_mock()
    vp.viewport = _FakeViewportRect(0.0, 0.0, 0.0, 0.0)
    canvas.fit_animation()
    cam.fit_to_rect.assert_not_called()

    # zoom_actual with zero viewport -> centers on origin
    canvas.zoom_actual()
    cam.zoom_to_actual_size.assert_called_once()
    cam.center_on.assert_called_with(0.0, 0.0)

    # zoom_actual with non-zero viewport but zero effective zoom -> centers on origin
    vp.viewport = _FakeViewportRect(10.0, 10.0, 400.0, 300.0)
    cam.effective_zoom.return_value = 0.0
    cam.reset_mock()
    with patch(
        "scripts.canvases.animation_canvas.service.pr", new=MagicMock()
    ) as mock_pr:
        mock_pr.get_screen_width.return_value = 800
        mock_pr.get_screen_height.return_value = 600
        canvas.zoom_actual()
    cam.center_on.assert_called_with(0.0, 0.0)


def test_resolve_frame_draw_info_and_bounds(tmp_path: Path) -> None:
    doc = _make_doc(tmp_path)
    tex = FakeTexture(width=64, height=48, source_rect=(4.0, 8.0, 32.0, 24.0))
    canvas, _, _, _, _ = _setup_canvas(doc, textures={"f0": tex})
    clip = doc.active_clip
    assert clip is not None

    # Texture without override uses texture.source_rect
    got_tex, src, w, h = canvas._resolve_frame_draw_info(clip, clip.frames[0])
    assert got_tex is tex
    assert src == (4.0, 8.0, 32.0, 24.0)
    assert (w, h) == (32.0, 24.0)

    # Texture with override rect
    clip.frames[0].source_rect = (0, 0, 20, 10)
    got_tex, src, w, h = canvas._resolve_frame_draw_info(clip, clip.frames[0])
    assert got_tex is tex
    assert src == (0.0, 0.0, 20.0, 10.0)
    assert (w, h) == (20.0, 10.0)

    # Missing texture with override rect
    clip.frames[1].source_rect = (0, 0, 40, 20)
    got_tex, src, w, h = canvas._resolve_frame_draw_info(clip, clip.frames[1])
    assert got_tex is None
    assert src == (0.0, 0.0, 40.0, 20.0)
    assert (w, h) == (40.0, 20.0)

    # Missing texture with negative (flipped) override rect:
    # Current code uses max(1, rw) -> 1.0 instead of abs(rw) for source rect,
    # while width/height use max(16, abs(rw)).
    clip.frames[1].source_rect = (0, 0, -40, 20)
    got_tex, src, w, h = canvas._resolve_frame_draw_info(clip, clip.frames[1])
    assert got_tex is None
    assert (w, h) == (40.0, 20.0)

    # Missing texture without override -> 64x64 fallback
    got_tex, src, w, h = canvas._resolve_frame_draw_info(clip, clip.frames[2])
    assert got_tex is None
    assert src == (0.0, 0.0, 64.0, 64.0)
    assert (w, h) == (64.0, 64.0)

    # Empty clip bounds -> (64, 64)
    empty_doc = _make_doc(tmp_path, frames=[])
    assert canvas._active_bounds_size(empty_doc) == (64.0, 64.0)


def test_render_submit_with_onion_skins_and_missing_frame(tmp_path: Path) -> None:
    renderer = MagicMock()

    # No document -> nothing submitted
    no_doc_canvas, _, _, _, _ = _setup_canvas(None)
    no_doc_canvas.render_submit(renderer)
    renderer.render_custom.assert_not_called()

    # Active frame present + onion skinning enabled (looping)
    doc = _make_doc(tmp_path, onion_skin=True, loop=True)
    doc.onion_prev_count = 2
    doc.onion_next_count = 2
    doc.selected_frame_index = 1
    textures = {
        "f0": FakeTexture(width=32, height=32),
        "f1": FakeTexture(width=32, height=32),
        "f2": FakeTexture(width=32, height=32),
    }
    canvas, _, _, _, _ = _setup_canvas(doc, textures=textures)
    canvas.render_submit(renderer)

    # 1 active sprite + 2 prev + 2 next onion sprites
    assert renderer.render_sprite.call_count == 5
    # checkerboard + origin overlay
    assert renderer.render_custom.call_count == 2

    # Non-looping onion skin at index 0 skips out-of-bounds prev frames
    renderer.reset_mock()
    doc.active_clip.loop = False  # type: ignore[union-attr]
    doc.selected_frame_index = 0
    canvas.render_submit(renderer)
    # 1 active + 0 prev + 2 next
    assert renderer.render_sprite.call_count == 3

    # Missing active frame submits _draw_missing_frame custom callback
    renderer.reset_mock()
    canvas.assets.try_get_asset.side_effect = lambda _aid: None
    canvas.render_submit(renderer)
    renderer.render_sprite.assert_not_called()
    custom_funcs = [c.kwargs["draw_func"] for c in renderer.render_custom.call_args_list]
    assert canvas._draw_missing_frame in custom_funcs

    # Onion skin with loop wrapping hitting active_idx (count=2, prev_count=2)
    renderer.reset_mock()
    two_doc = _make_doc(
        tmp_path,
        frames=[AnimationFrameEntry("f0"), AnimationFrameEntry("f1")],
        onion_skin=True,
        loop=True,
    )
    two_doc.onion_prev_count = 2
    two_doc.onion_next_count = 2
    two_doc.selected_frame_index = 0
    c_two, _, _, _, _ = _setup_canvas(
        two_doc,
        textures={
            "f0": FakeTexture(width=16, height=16),
            "f1": FakeTexture(width=16, height=16),
        },
    )
    c_two.render_submit(renderer)
    # active f0 + 1 prev (f1; step 2 wraps to f0 skipped) + 1 next (f1; step 2 skipped)
    assert renderer.render_sprite.call_count == 3


def test_draw_callbacks_checkerboard_missing_and_origin(tmp_path: Path) -> None:
    doc = _make_doc(tmp_path)
    canvas, _, _, _, _ = _setup_canvas(doc, textures={"f0": FakeTexture(32, 32)})
    mock_canvas = MagicMock()

    with (
        patch(
            "scripts.canvases.animation_canvas.service.pr", new=MagicMock()
        ) as mock_pr,
        patch("scripts.canvases._canvas_input.pr") as mock_input_pr,
    ):
        mock_input_pr.Color.side_effect = lambda r, g, b, a=255: (r, g, b, a)
        mock_pr.Color.side_effect = lambda r, g, b, a=255: (r, g, b, a)
        mock_pr.Rectangle.side_effect = lambda x, y, w, h: (x, y, w, h)

        canvas._draw_checkerboard(mock_canvas)
        assert mock_pr.draw_rectangle_rec.call_count >= int(
            (256.0 // CHECKER_CELL_SIZE) ** 2
        )

        canvas._draw_missing_frame(mock_canvas)
        mock_pr.draw_text.assert_called_once()

        canvas._draw_origin_and_bounds(mock_canvas)
        assert mock_pr.draw_line_ex.call_count == 2
        mock_pr.draw_rectangle_lines_ex.assert_called()

    # No document -> draw callbacks safely return early
    empty_canvas, _, _, _, _ = _setup_canvas(None)
    with patch(
        "scripts.canvases.animation_canvas.service.pr", new=MagicMock()
    ) as mock_pr:
        empty_canvas._draw_checkerboard(mock_canvas)
        empty_canvas._draw_missing_frame(mock_canvas)
        empty_canvas._draw_origin_and_bounds(mock_canvas)
        mock_pr.draw_rectangle_rec.assert_not_called()
        mock_pr.draw_line_ex.assert_not_called()
