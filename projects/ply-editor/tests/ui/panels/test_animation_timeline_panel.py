"""Flow-oriented unit tests for AnimationTimeline panel."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

from imgui_bundle import imgui

EDITOR_ROOT = Path(__file__).resolve().parents[3]
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

import plyunit  # noqa: E402
from scripts.core import events  # noqa: E402
from scripts.core.models.asset_document import GridParams  # noqa: E402
from scripts.core.models.document import DocumentKind  # noqa: E402
from scripts.core.models.animation_document import (  # noqa: E402
    AnimationClipEntry,
    AnimationDocument,
    AnimationFrameEntry,
)
from scripts.services.history import HistoryService  # noqa: E402
from scripts.services.metadata import MetadataService  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402
from scripts.ui.panels.animation_timeline import (  # noqa: E402
    AnimationTimeline,
    compute_timeline_blocks,
    pick_ruler_tick_step,
    time_to_timeline_x,
    timeline_x_to_time,
)
from tests.conftest import FakeTexture  # noqa: E402


def _new_ctx():
    ctx = imgui.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(1280.0, 300.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    io.fonts.add_font_default()
    return ctx


def _make_doc() -> AnimationDocument:
    clip = AnimationClipEntry(
        name="run",
        loop=True,
        paused=False,
        speed=1.0,
        default_duration=0.2,
        frames=[
            AnimationFrameEntry(asset_id="hero:run_0"),
            AnimationFrameEntry(asset_id="hero:run_1", duration=0.4),
        ],
    )
    return AnimationDocument(kind=DocumentKind.ANIMATION, clips={"run": clip}, active_clip_name="run", selected_frame_index=0)


def _draw(panel: AnimationTimeline) -> None:
    imgui.new_frame()
    imgui.set_next_window_size(imgui.ImVec2(1200.0, 220.0))
    imgui.begin("anim_tl_test")
    panel.draw()
    imgui.end()
    imgui.render()


def test_timeline_math_helpers() -> None:
    empty_clip = AnimationClipEntry(name="empty", frames=[])
    assert compute_timeline_blocks(empty_clip) == []
    assert time_to_timeline_x([], 1.0) == 0.0
    assert timeline_x_to_time([], 50.0) == 0.0

    clip = AnimationClipEntry(
        name="run",
        default_duration=0.2,
        frames=[
            AnimationFrameEntry(asset_id="a"),
            AnimationFrameEntry(asset_id="b", duration=0.4),
        ],
    )
    spans = compute_timeline_blocks(clip, px_per_sec=100.0, zoom=1.0, min_width=60.0, gap=4.0)
    assert len(spans) == 2
    assert spans[0].start_time == 0.0
    assert spans[0].end_time == 0.2
    assert spans[1].start_time == 0.2
    assert time_to_timeline_x(spans, -1.0) == 0.0
    assert time_to_timeline_x(spans, 0.1) == spans[0].x + spans[0].width * 0.5
    assert time_to_timeline_x(spans, 99.0) == spans[-1].x_end
    assert timeline_x_to_time(spans, -10.0) == 0.0
    # Gap between span 0 and span 1 maps to span 0 end_time
    assert timeline_x_to_time(spans, spans[0].x_end + 1.0) == spans[0].end_time
    assert timeline_x_to_time(spans, 9999.0) == spans[-1].end_time

    assert pick_ruler_tick_step(2000.0) == 0.05
    assert pick_ruler_tick_step(1.0) == 5.0


def test_timeline_empty_and_no_clip_states(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    hist = HistoryService(project=proj)
    assets = MagicMock()
    assets.try_get_asset.return_value = None
    panel = AnimationTimeline(
        proj,
        plyunit.EventBus(),
        metadata=MetadataService(project=proj),
        assets=assets,
        history=hist,
    )

    ctx = _new_ctx()
    try:
        # No active doc
        _draw(panel)
        panel.open_add_frames_picker()
        assert panel._picker._on_confirm is None

        # Active AnimationDocument with no clips
        doc = AnimationDocument(kind=DocumentKind.ANIMATION, clips={}, active_clip_name=None)
        proj.workspace.add(doc)
        _draw(panel)

        # Clip with no frames renders empty-track hint
        doc.clips["idle"] = AnimationClipEntry(name="idle", frames=[])
        doc.active_clip_name = "idle"
        _draw(panel)
    finally:
        imgui.destroy_context(ctx)


def test_timeline_transport_controls_and_frame_actions(tmp_path: Path) -> None:
    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    doc = _make_doc()
    proj.workspace.add(doc)
    bus = plyunit.EventBus()
    hist = HistoryService(project=proj)
    assets = MagicMock()
    assets.try_get_asset.return_value = FakeTexture(width=64, height=32, source_rect=(0, 0, 16, 16))
    emitted: list[tuple[str, object]] = []
    for ev in (
        events.ANIMATION_PLAY_TOGGLE,
        events.ANIMATION_STOP,
        events.ANIMATION_STEP_FRAME,
    ):
        bus.subscribe(ev, lambda *a, _ev=ev: emitted.append((_ev, a[0] if a else None)))

    panel = AnimationTimeline(
        proj,
        bus,
        metadata=MetadataService(project=proj),
        assets=assets,
        history=hist,
    )
    ctx = _new_ctx()
    try:
        # Transport buttons publish expected events
        with patch(
            "scripts.ui.panels.animation_timeline.widgets.icon_button",
            side_effect=lambda _ic, id_suffix="", **_kw: id_suffix in (
                "tl_play",
                "tl_stop",
                "tl_prev",
                "tl_next",
                "tl_dup",
            ),
        ):
            _draw(panel)
        assert (events.ANIMATION_PLAY_TOGGLE, None) in emitted
        assert (events.ANIMATION_STOP, None) in emitted
        assert (events.ANIMATION_STEP_FRAME, -1) in emitted
        assert (events.ANIMATION_STEP_FRAME, 1) in emitted
        clip = doc.active_clip
        assert clip is not None
        assert len(clip.frames) == 3  # duplicated

        # Delete selected frame
        with patch(
            "scripts.ui.panels.animation_timeline.widgets.icon_button",
            side_effect=lambda _ic, id_suffix="", **_kw: id_suffix == "tl_del",
        ):
            _draw(panel)
        assert len(clip.frames) == 2

        # Loop and onion skin toggles
        with patch(
            "scripts.ui.panels.animation_timeline.widgets.toggle_icon_button",
            return_value=True,
        ):
            _draw(panel)
        assert clip.loop is False
        assert doc.onion_skin is True

        # Add frames picker callback appends frames via history
        panel.open_add_frames_picker()
        assert panel._picker._on_confirm is not None
        cb = panel._picker._on_confirm
        assert cb is not None
        cb(["hero:run_2"])
        assert len(clip.frames) == 3

        # Speed drag & zoom slider
        with (
            patch(
                "scripts.ui.panels.animation_timeline.imgui.drag_float",
                return_value=(True, 2.0),
            ),
            patch(
                "scripts.ui.panels.animation_timeline.imgui.slider_float",
                return_value=(True, 1.5),
            ),
        ):
            _draw(panel)
        assert clip.speed == 2.0
        assert doc.timeline_zoom == 1.5

        # Move frame right via '>' button: span 0 moves hero:run_0 -> 1, then span 1 moves it -> 2
        with patch(
            "scripts.ui.panels.animation_timeline.imgui.small_button",
            side_effect=lambda lbl: lbl == ">",
        ):
            _draw(panel)
        assert len(clip.frames) == 3

        # Playing & paused status labels render cleanly
        doc.is_playing = True
        _draw(panel)
        clip.paused = True
        _draw(panel)

        # Missing texture frame block renders missing style
        assets.try_get_asset.return_value = None
        _draw(panel)
    finally:
        imgui.destroy_context(ctx)


def test_timeline_thumbnail_uvs_and_grid_confirm_metadata(tmp_path: Path) -> None:
    proj_root = tmp_path / "proj"
    proj_root.mkdir()
    anim_path = proj_root / "data" / "animations" / "hand-animations.json"
    anim_path.parent.mkdir(parents=True)
    anim_path.write_text("{}", encoding="utf-8")

    proj = ProjectService(global_config_path=tmp_path / "settings.json")
    proj.open_project(proj_root)
    clip = AnimationClipEntry(
        name="hand-flash",
        default_duration=0.1,
        frames=[
            AnimationFrameEntry(
                asset_id="front_arm_flash_burst",
                source_rect=(0, 0, 16, 16),
            )
        ],
    )
    doc = AnimationDocument(
        kind=DocumentKind.ANIMATION,
        file_path=anim_path,
        clips={"hand-flash": clip},
        active_clip_name="hand-flash",
        selected_frame_index=0,
    )
    proj.workspace.add(doc)
    hist = HistoryService(project=proj)
    assets = MagicMock()
    assets.try_get_asset.return_value = FakeTexture(width=96, height=16)
    meta = MetadataService(project=proj)
    panel = AnimationTimeline(
        proj, plyunit.EventBus(), metadata=meta, assets=assets, history=hist
    )

    ctx = _new_ctx()
    try:
        captured_uvs: list[tuple[tuple[float, float], tuple[float, float]]] = []
        orig_get_dl = imgui.get_window_draw_list

        class _DrawListSpy:
            def __init__(self, inner) -> None:
                self._inner = inner

            def add_image(self, tex_ref, p_min, p_max, uv0, uv1) -> None:
                captured_uvs.append(((uv0.x, uv0.y), (uv1.x, uv1.y)))
                self._inner.add_image(tex_ref, p_min, p_max, uv0, uv1)

            def __getattr__(self, name: str):
                return getattr(self._inner, name)

        with patch(
            "scripts.ui.panels.animation_timeline.imgui.get_window_draw_list",
            side_effect=lambda: _DrawListSpy(orig_get_dl()),
        ):
            _draw(panel)

        assert captured_uvs
        uv0, uv1 = captured_uvs[0]
        assert abs(uv0[0] - 0.0) < 1e-5
        assert abs(uv0[1] - 0.0) < 1e-5
        assert abs(uv1[0] - (16.0 / 96.0)) < 1e-5
        assert abs(uv1[1] - 1.0) < 1e-5

        # Grid picker confirmation saves metadata and appends explicit source_rect frames
        panel.open_add_frames_picker()
        assert panel._picker._on_grid_request is not None
        panel._picker._on_grid_request("front_arm_flash_burst")
        assert panel._grid_picker._on_confirm is not None
        confirm_cb = panel._grid_picker._on_confirm
        grid_cfg = GridParams(cell_width=16, cell_height=16)
        confirm_cb(
            "front_arm_flash_burst",
            [(16, 0, 16, 16), (32, 0, 16, 16)],
            grid_cfg,
            None,
        )

        assert len(clip.frames) == 3
        assert clip.default_source_rect is None
        assert clip.frames[1].source_rect == (16, 0, 16, 16)
        assert clip.frames[2].source_rect == (32, 0, 16, 16)
        assert (
            meta.get_animation_asset_grid(
                anim_path, "front_arm_flash_burst", session_id=doc.session_id
            )
            is not None
        )
        hist.undo()
        assert len(clip.frames) == 1
    finally:
        imgui.destroy_context(ctx)
