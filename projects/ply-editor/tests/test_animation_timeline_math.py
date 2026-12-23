from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

EDITOR_ROOT = Path(__file__).resolve().parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.models.animation_document import (  # noqa: E402
    AnimationClipEntry,
    AnimationDocument,
    AnimationFrameEntry,
    clip_total_duration,
    frame_at_time,
    proportional_block_width,
)
import scripts.canvases.animation_canvas.service as anim_canvas_mod  # noqa: E402
from scripts.canvases.animation_canvas import (  # noqa: E402
    CROSSHAIR_SCREEN_HALF_LEN,
    CROSSHAIR_SCREEN_THICKNESS,
    MIN_OVERLAY_ZOOM,
    AnimationCanvas,
    origin_overlay_metrics,
)
from scripts.ui.framework import layout as layout_mod  # noqa: E402
from scripts.ui.panels.animation_timeline import (  # noqa: E402
    TIMELINE_DEFAULT_PX_PER_SEC,
    TIMELINE_MIN_BLOCK_WIDTH,
    compute_timeline_blocks,
    pick_ruler_tick_step,
    time_to_timeline_x,
    timeline_x_to_time,
)


def test_proportional_block_width_and_timeline_mapping() -> None:
    clip = AnimationClipEntry(
        name="walk",
        default_duration=0.1,
        frames=[
            AnimationFrameEntry(asset_id="f0", duration=0.02),
            AnimationFrameEntry(asset_id="f1", duration=0.50),
        ],
    )

    assert clip_total_duration(clip) == pytest.approx(0.52)
    assert proportional_block_width(
        0.02,
        px_per_sec=TIMELINE_DEFAULT_PX_PER_SEC,
        zoom=1.0,
        min_width=TIMELINE_MIN_BLOCK_WIDTH,
    ) == pytest.approx(TIMELINE_MIN_BLOCK_WIDTH)
    assert proportional_block_width(
        0.50,
        px_per_sec=TIMELINE_DEFAULT_PX_PER_SEC,
        zoom=1.0,
        min_width=TIMELINE_MIN_BLOCK_WIDTH,
    ) == pytest.approx(210.0)

    spans = compute_timeline_blocks(clip)
    assert len(spans) == 2
    assert spans[0].width == pytest.approx(TIMELINE_MIN_BLOCK_WIDTH)
    assert spans[1].width == pytest.approx(210.0)

    for t in (0.0, 0.01, 0.02, 0.27, 0.52):
        x = time_to_timeline_x(spans, t)
        assert timeline_x_to_time(spans, x) == pytest.approx(t, abs=1e-5)

    assert frame_at_time(clip, 0.01)[0] == 0
    assert frame_at_time(clip, 0.02)[0] == 1
    assert frame_at_time(clip, 0.50)[0] == 1


def test_dock_layout_compute_with_bottom_panel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_vp = SimpleNamespace(
        work_pos=SimpleNamespace(x=0.0, y=20.0),
        work_size=SimpleNamespace(x=1280.0, y=720.0),
    )
    monkeypatch.setattr(layout_mod.imgui, "get_main_viewport", lambda: fake_vp)

    dock = layout_mod.DockLayout()
    dock.show_bottom = False
    left, center, right = dock.compute(has_tabs=True)
    assert (left.width, right.width) == (dock.left_width, dock.right_width)
    assert center.width == pytest.approx(1280.0 - dock.left_width - dock.right_width)
    assert dock.bottom_rect.height == 0.0
    full_vp_h = dock.viewport.height

    dock.show_bottom = True
    left2, center2, right2 = dock.compute(has_tabs=True)
    assert (left2, center2, right2) == (left, center, right)
    assert dock.bottom_rect.height == pytest.approx(layout_mod.DEFAULT_BOTTOM_HEIGHT)
    assert dock.viewport.height == pytest.approx(
        full_vp_h - layout_mod.DEFAULT_BOTTOM_HEIGHT
    )
    assert dock.bottom_rect.y == pytest.approx(dock.viewport.y + dock.viewport.height)
    assert dock.bottom_rect.width == pytest.approx(center.width)

    dock.compute(has_tabs=False)
    assert dock.bottom_rect.height == 0.0


def test_animation_canvas_playback_and_empty_timeline_helpers() -> None:
    empty_clip = AnimationClipEntry(name="empty")
    assert frame_at_time(empty_clip, 0.5) == (-1, 0.0)
    assert compute_timeline_blocks(empty_clip) == []
    assert time_to_timeline_x([], 0.2) == 0.0
    assert timeline_x_to_time([], 50.0) == 0.0
    assert pick_ruler_tick_step(TIMELINE_DEFAULT_PX_PER_SEC * 0.25) == 1.0
    assert pick_ruler_tick_step(TIMELINE_DEFAULT_PX_PER_SEC * 4.0) == 0.05

    doc = AnimationDocument.new_empty()
    doc.add_frames(["f0", "f1"])
    assert doc.active_clip is not None
    doc.active_clip.default_duration = 0.2
    doc.active_clip.loop = False
    doc.select_frame(0, sync_playhead=True)

    canvas = object.__new__(AnimationCanvas)
    canvas.ctx = SimpleNamespace(workspace=SimpleNamespace(active=doc))  # type: ignore[assignment]

    doc.active_clip.paused = True
    canvas.toggle_play()
    assert doc.is_playing is True
    canvas._update_playback(doc, 0.15)
    assert doc.playhead_time == 0.0

    doc.active_clip.paused = False
    canvas._update_playback(doc, 0.25)
    assert doc.selected_frame_index == 1
    assert doc.playhead_time == pytest.approx(0.25)

    canvas._update_playback(doc, 0.30)
    assert doc.playhead_time == pytest.approx(0.4)
    assert not doc.is_playing

    canvas.toggle_play()
    assert doc.is_playing
    assert doc.playhead_time == 0.0
    assert doc.selected_frame_index == 0

    canvas.stop_playback()
    assert not doc.is_playing
    assert doc.playhead_time == 0.0


def test_origin_overlay_metrics_screen_consistent_across_zooms() -> None:
    for zoom in (0.25, 0.5, 1.0, 4.0, 16.0, 32.0):
        arm, thickness = origin_overlay_metrics(zoom)
        assert arm * zoom == pytest.approx(CROSSHAIR_SCREEN_HALF_LEN)
        assert thickness * zoom == pytest.approx(CROSSHAIR_SCREEN_THICKNESS)

    for bad_zoom in (0.0, -2.0):
        arm, thickness = origin_overlay_metrics(bad_zoom)
        assert arm == pytest.approx(CROSSHAIR_SCREEN_HALF_LEN / MIN_OVERLAY_ZOOM)
        assert thickness == pytest.approx(CROSSHAIR_SCREEN_THICKNESS / MIN_OVERLAY_ZOOM)


def test_draw_origin_and_bounds_scales_crosshair_and_bounds_with_zoom(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    doc = AnimationDocument.new_empty()
    doc.add_frames(["hero_0"])

    ui = SimpleNamespace(color_u8=lambda _theme, _key: (255, 0, 0, 255))
    canvas = object.__new__(AnimationCanvas)
    canvas.ctx = SimpleNamespace(  # type: ignore[assignment]
        workspace=SimpleNamespace(active=doc),
        global_=SimpleNamespace(ui=ui, theme="dark"),
    )
    canvas.assets = SimpleNamespace(  # type: ignore[assignment]
        get_asset=lambda _asset_id: (_ for _ in ()).throw(KeyError(_asset_id)),
        try_get_asset=lambda _asset_id: None,
    )

    line_calls: list[tuple[tuple[float, float], tuple[float, float], float]] = []
    rect_calls: list[tuple[tuple[float, float, float, float], float]] = []

    fake_pr = SimpleNamespace(
        rl_set_texture=lambda _id: None,
        Color=lambda r, g, b, a: (r, g, b, a),
        Rectangle=lambda x, y, w, h: (x, y, w, h),
        draw_line_ex=lambda start, end, thickness, _col: line_calls.append((
            start,
            end,
            thickness,
        )),
        draw_rectangle_lines_ex=lambda rect, thickness, _col: rect_calls.append((
            rect,
            thickness,
        )),
    )
    import scripts.canvases._canvas_input as canvas_input_mod

    monkeypatch.setattr(anim_canvas_mod, "pr", fake_pr)
    monkeypatch.setattr(canvas_input_mod, "pr", fake_pr)

    for zoom in (0.25, 16.0):
        line_calls.clear()
        rect_calls.clear()
        canvas.camera = SimpleNamespace(effective_zoom=lambda z=zoom: z)  # type: ignore[assignment]
        canvas._draw_origin_and_bounds(None)  # type: ignore[arg-type]

        expected_arm = CROSSHAIR_SCREEN_HALF_LEN / zoom
        expected_thickness = CROSSHAIR_SCREEN_THICKNESS / zoom
        assert len(line_calls) == 2
        assert line_calls[0][0] == pytest.approx((-expected_arm, 0.0))
        assert line_calls[0][1] == pytest.approx((expected_arm, 0.0))
        assert line_calls[0][2] == pytest.approx(expected_thickness)
        assert line_calls[1][0] == pytest.approx((0.0, -expected_arm))
        assert line_calls[1][1] == pytest.approx((0.0, expected_arm))
        assert line_calls[1][2] == pytest.approx(expected_thickness)

        assert len(rect_calls) == 1
        assert rect_calls[0][1] == pytest.approx(expected_thickness)
