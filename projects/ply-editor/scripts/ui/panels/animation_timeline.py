"""Bottom-docked animation timeline panel with proportional frame blocks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.commands.animation_commands import (
    AddFrameEntriesCommand,
    AddFramesCommand,
    DeleteFrameCommand,
    DuplicateFrameCommand,
    MoveFrameCommand,
    SetClipPropertyCommand,
)
from scripts.core.models.animation_document import (
    AnimationClipEntry,
    AnimationDocument,
    AnimationFrameEntry,
    Rect4i,
    clip_total_duration,
    effective_frame_duration,
    effective_source_rect,
    proportional_block_width,
)
from scripts.core.models.asset_document import GridParams
from scripts.ui import widgets
from scripts.ui.framework import icons, imgui_ctx, text_utils, theme
from scripts.ui.modals.asset_picker import AssetPickerModal, compute_texture_uvs
from scripts.ui.modals.grid_frame_picker import GridFramePickerModal
from scripts.ui.panels.base import Panel

if TYPE_CHECKING:
    import plyunit
    from scripts.services.assets import AssetService
    from scripts.services.history import HistoryService
    from scripts.services.metadata import MetadataService
    from scripts.services.project import ProjectService

__all__ = (
    "TIMELINE_DEFAULT_PX_PER_SEC",
    "TIMELINE_MIN_BLOCK_WIDTH",
    "TIMELINE_RULER_HEIGHT",
    "TIMELINE_TRACK_HEIGHT",
    "TIMELINE_TRANSPORT_HEIGHT",
    "AnimationTimeline",
    "TimelineBlockSpan",
    "compute_timeline_blocks",
    "pick_ruler_tick_step",
    "time_to_timeline_x",
    "timeline_x_to_time",
)

TIMELINE_TRANSPORT_HEIGHT: Final[float] = 34.0
TIMELINE_RULER_HEIGHT: Final[float] = 24.0
TIMELINE_TRACK_HEIGHT: Final[float] = 92.0
TIMELINE_MIN_BLOCK_WIDTH: Final[float] = 68.0
TIMELINE_DEFAULT_PX_PER_SEC: Final[float] = 420.0
BLOCK_GAP: Final[float] = 3.0
THUMB_SIZE: Final[float] = 40.0


@dataclass(frozen=True, slots=True)
class TimelineBlockSpan:
    """Layout span of a single frame block in timeline content coordinates."""

    index: int
    start_time: float
    duration: float
    x: float
    width: float

    @property
    def end_time(self) -> float:
        return self.start_time + self.duration

    @property
    def x_end(self) -> float:
        return self.x + self.width


def compute_timeline_blocks(
    clip: AnimationClipEntry,
    *,
    px_per_sec: float = TIMELINE_DEFAULT_PX_PER_SEC,
    zoom: float = 1.0,
    min_width: float = TIMELINE_MIN_BLOCK_WIDTH,
    gap: float = BLOCK_GAP,
) -> list[TimelineBlockSpan]:
    spans: list[TimelineBlockSpan] = []
    cursor_x = 0.0
    cursor_t = 0.0
    for idx, frame in enumerate(clip.frames):
        dur = effective_frame_duration(clip, frame)
        width = proportional_block_width(
            dur, px_per_sec=px_per_sec, zoom=zoom, min_width=min_width
        )
        spans.append(
            TimelineBlockSpan(
                index=idx,
                start_time=cursor_t,
                duration=dur,
                x=cursor_x,
                width=width,
            )
        )
        cursor_x += width + gap
        cursor_t += dur
    return spans


def time_to_timeline_x(spans: list[TimelineBlockSpan], t: float) -> float:
    if not spans:
        return 0.0
    if t <= 0.0:
        return spans[0].x
    for span in spans:
        if t <= span.end_time or span is spans[-1]:
            frac = max(0.0, min(1.0, (t - span.start_time) / max(1e-6, span.duration)))
            return span.x + frac * span.width
    return spans[-1].x_end


def timeline_x_to_time(spans: list[TimelineBlockSpan], x: float) -> float:
    if not spans:
        return 0.0
    if x <= spans[0].x:
        return 0.0
    for span in spans:
        if x <= span.x_end:
            frac = max(0.0, min(1.0, (x - span.x) / max(1e-6, span.width)))
            return span.start_time + frac * span.duration
        if span is not spans[-1]:
            next_span = spans[span.index + 1]
            if x < next_span.x:
                return span.end_time
    return spans[-1].end_time


def pick_ruler_tick_step(px_per_sec_scaled: float) -> float:
    for step in (0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0):
        if step * px_per_sec_scaled >= 56.0:
            return step
    return 5.0


class AnimationTimeline(Panel):
    """Transport bar, time ruler, and proportional frame strip for animations."""

    def __init__(
        self,
        ctx: ProjectService,
        bus: plyunit.EventBus,
        *,
        metadata: MetadataService,
        assets: AssetService,
        history: HistoryService,
    ) -> None:
        super().__init__(ctx, bus)
        self._metadata: MetadataService = metadata
        self._assets: AssetService = assets
        self._history: HistoryService = history
        self._picker = AssetPickerModal("##timeline_asset_picker", assets=assets)
        self._grid_picker = GridFramePickerModal(
            "##timeline_grid_frame_picker",
            assets=assets,
            project=ctx,
        )
        self._scrubbing: bool = False

    def _open_change_asset_for_grid(self, current_asset_id: str) -> None:
        def _on_pick_single(selected_ids: list[str]) -> None:
            if selected_ids:
                self._open_grid_picker_for_asset(selected_ids[0])

        self._picker.open("single", _on_pick_single, initial_asset_id=current_asset_id)

    def _open_grid_picker_for_asset(self, asset_id: str) -> None:
        active = self.ctx.workspace.active
        if not isinstance(active, AnimationDocument) or active.active_clip is None:
            return
        saved_grid = (
            self._metadata.get_animation_asset_grid(
                active.file_path, asset_id, session_id=active.session_id
            )
            or GridParams()
        )

        def _on_grid_confirm(
            chosen_asset_id: str,
            rects: list[Rect4i],
            grid: GridParams,
            duration_override: float | None,
        ) -> None:
            doc = self.ctx.workspace.active
            if not isinstance(doc, AnimationDocument) or not rects:
                return
            self._metadata.set_animation_asset_grid(
                doc.file_path,
                chosen_asset_id,
                grid,
                session_id=doc.session_id,
            )
            entries = [
                AnimationFrameEntry(
                    asset_id=chosen_asset_id,
                    duration=duration_override,
                    source_rect=rect,
                )
                for rect in rects
            ]
            if doc.active_clip_name is not None:
                self._history.execute(
                    AddFrameEntriesCommand(doc, doc.active_clip_name, entries)
                )
            else:
                doc.add_frame_entries(entries)

        self._grid_picker.open(
            "multi",
            asset_id=asset_id,
            initial_grid=saved_grid,
            default_duration=active.active_clip.default_duration,
            on_confirm=_on_grid_confirm,
            on_change_asset=self._open_change_asset_for_grid,
        )

    def open_add_frames_picker(self) -> None:
        doc = self.ctx.workspace.active
        if not isinstance(doc, AnimationDocument) or doc.active_clip is None:
            return

        def _on_pick(selected_ids: list[str]) -> None:
            active = self.ctx.workspace.active
            if isinstance(active, AnimationDocument) and selected_ids:
                if active.active_clip_name is not None:
                    self._history.execute(
                        AddFramesCommand(active, active.active_clip_name, selected_ids)
                    )
                else:
                    active.add_frames(selected_ids)

        self._picker.open(
            "multi",
            _on_pick,
            on_grid_request=self._open_grid_picker_for_asset,
        )

    def draw(self) -> None:
        doc = self.ctx.workspace.active
        if not isinstance(doc, AnimationDocument):
            return

        clip = doc.active_clip
        if clip is None:
            widgets.disabled_text("No animation clips. Create one in the right panel.")
            return

        with theme.style_var(
            item_spacing=imgui.ImVec2(4.0, 4.0),
            frame_padding=imgui.ImVec2(5.0, 3.0),
        ):
            self._draw_transport_bar(doc, clip)
            imgui.separator()
            self._draw_ruler_and_track(doc, clip)

        self._picker.draw()
        self._grid_picker.draw()

    def _draw_transport_bar(
        self, doc: AnimationDocument, clip: AnimationClipEntry
    ) -> None:
        total_dur = clip_total_duration(clip)
        frame_count = len(clip.frames)
        cur_idx = (
            doc.selected_frame_index + 1
            if 0 <= doc.selected_frame_index < frame_count
            else 0
        )

        is_running = doc.is_playing and not clip.paused
        play_icon = icons.PAUSE if is_running else icons.PLAY
        play_tip = "Pause (Space)" if is_running else "Play (Space)"
        if widgets.icon_button(play_icon, id_suffix="tl_play", tooltip=play_tip):
            self.bus.publish(events.ANIMATION_PLAY_TOGGLE)

        imgui.same_line()
        if widgets.icon_button(
            icons.STOP, id_suffix="tl_stop", tooltip="Stop and rewind"
        ):
            self.bus.publish(events.ANIMATION_STOP)

        imgui.same_line()
        if widgets.icon_button(
            icons.STEP_BACKWARD,
            id_suffix="tl_prev",
            tooltip="Previous frame (Left)",
        ):
            self.bus.publish(events.ANIMATION_STEP_FRAME, -1)

        imgui.same_line()
        if widgets.icon_button(
            icons.STEP_FORWARD,
            id_suffix="tl_next",
            tooltip="Next frame (Right)",
        ):
            self.bus.publish(events.ANIMATION_STEP_FRAME, 1)

        imgui.same_line()
        if widgets.toggle_icon_button(
            clip.loop,
            icon_active=icons.LOOP,
            icon_inactive=icons.LOOP,
            id_suffix="tl_loop",
            tooltip_active="Loop: ON (click to disable)",
            tooltip_inactive="Loop: OFF (click to enable)",
        ):
            self._history.execute(
                SetClipPropertyCommand(doc, clip.name, "loop", clip.loop, not clip.loop)
            )

        imgui.same_line()
        if widgets.toggle_icon_button(
            doc.onion_skin,
            icon_active=icons.ONION_SKIN,
            icon_inactive=icons.ONION_SKIN,
            id_suffix="tl_onion",
            tooltip_active="Onion Skin: ON",
            tooltip_inactive="Onion Skin: OFF",
        ):
            doc.onion_skin = not doc.onion_skin

        imgui.same_line()
        if widgets.button("...", tooltip="Onion skin frame counts"):
            imgui.open_popup("##onion_skin_cfg")
        with imgui_ctx.popup("##onion_skin_cfg") as popup_open:
            if popup_open:
                imgui.text_unformatted("Onion Skin Frames")
                imgui.separator()
                imgui.set_next_item_width(90.0)
                c_prev, v_prev = imgui.input_int(
                    "Prev##onion_prev", doc.onion_prev_count
                )
                if c_prev:
                    doc.onion_prev_count = max(0, min(5, v_prev))
                imgui.set_next_item_width(90.0)
                c_next, v_next = imgui.input_int(
                    "Next##onion_next", doc.onion_next_count
                )
                if c_next:
                    doc.onion_next_count = max(0, min(5, v_next))

        imgui.same_line()
        imgui.text_unformatted(f"Frame {cur_idx}/{frame_count}")
        imgui.same_line()
        imgui.text_unformatted(f"| {doc.playhead_time:05.2f}s")
        imgui.same_line()
        with theme.muted_text():
            imgui.text_unformatted(f"/ {total_dur:05.2f}s")

        if clip.paused:
            imgui.same_line()
            with theme.style_color(text=self._theme_color("error")):
                imgui.text_unformatted("[Clip Paused]")
        elif doc.is_playing:
            imgui.same_line()
            with theme.style_color(text=self._theme_color("status_playing")):
                imgui.text_unformatted("[Playing]")

        imgui.same_line()
        imgui.set_next_item_width(64.0)
        speed_changed, next_speed = imgui.drag_float(
            "##tl_speed", clip.speed, 0.05, 0.05, 10.0, "%.2fx"
        )
        if imgui.is_item_activated():
            self._history.begin_gesture()
        if speed_changed:
            clamped = max(0.05, float(next_speed))
            self._history.execute(
                SetClipPropertyCommand(doc, clip.name, "speed", clip.speed, clamped)
            )
        if imgui.is_item_deactivated():
            self._history.end_gesture()
        text_utils.set_tooltip("Clip playback speed multiplier")

        add_label = f"{icons.ADD} Add Frames..."
        add_w = widgets.button_width(add_label)
        dup_w = widgets.icon_button_width(icons.DUPLICATE)
        del_w = widgets.icon_button_width(icons.DELETE)
        zoom_w = 90.0
        spacing = imgui.get_style().item_spacing.x
        right_w = add_w + dup_w + del_w + zoom_w + spacing * 3.0
        if imgui.get_content_region_avail().x > right_w + 16.0:
            widgets.align_right(right_w, same_line=True)

        if widgets.button(
            add_label,
            tooltip="Pick textures or slice a single spritesheet into grid frames",
        ):
            self.open_add_frames_picker()

        imgui.same_line()
        has_sel = 0 <= doc.selected_frame_index < frame_count
        with theme.disabled(not has_sel):
            if widgets.icon_button(
                icons.DUPLICATE,
                id_suffix="tl_dup",
                tooltip="Duplicate selected frame",
            ):
                self._history.execute(
                    DuplicateFrameCommand(doc, clip.name, doc.selected_frame_index)
                )

        imgui.same_line()
        with theme.disabled(not has_sel):
            if widgets.icon_button(
                icons.DELETE,
                id_suffix="tl_del",
                tooltip="Delete selected frame (Delete)",
            ):
                self._history.execute(
                    DeleteFrameCommand(doc, clip.name, doc.selected_frame_index)
                )

        imgui.same_line()
        imgui.set_next_item_width(zoom_w)
        z_changed, z_val = imgui.slider_float(
            "##tl_zoom", doc.timeline_zoom, 0.25, 4.0, "Zoom %.2fx"
        )
        if z_changed:
            doc.timeline_zoom = max(0.25, min(4.0, float(z_val)))

    def _draw_ruler_and_track(
        self, doc: AnimationDocument, clip: AnimationClipEntry
    ) -> None:
        spans = compute_timeline_blocks(
            clip,
            px_per_sec=TIMELINE_DEFAULT_PX_PER_SEC,
            zoom=doc.timeline_zoom,
            min_width=TIMELINE_MIN_BLOCK_WIDTH,
        )
        total_content_w = spans[-1].x_end + 24.0 if spans else 200.0
        avail = imgui.get_content_region_avail()
        scroll_h = max(TIMELINE_RULER_HEIGHT + TIMELINE_TRACK_HEIGHT + 16.0, avail.y)

        with (
            theme.style_color(child_bg=self._theme_color("timeline_bg")),
            imgui_ctx.child(
                "##tl_scroll",
                imgui.ImVec2(0.0, scroll_h),
                int(imgui.ChildFlags_.borders),
                int(imgui.WindowFlags_.horizontal_scrollbar),
            ),
        ):
            origin = imgui.get_cursor_screen_pos()
            draw_w = max(imgui.get_content_region_avail().x, total_content_w)

            imgui.invisible_button(
                "##tl_ruler_hit", imgui.ImVec2(draw_w, TIMELINE_RULER_HEIGHT)
            )
            ruler_hovered = imgui.is_item_hovered()
            ruler_active = imgui.is_item_active()
            if ruler_active or (ruler_hovered and imgui.is_mouse_clicked(0)):
                self._scrubbing = True
            if not imgui.is_mouse_down(0):
                self._scrubbing = False
            if self._scrubbing and spans:
                mouse_x = imgui.get_io().mouse_pos.x - origin.x
                doc.is_playing = False
                doc.set_playhead_time(timeline_x_to_time(spans, mouse_x))

            draw_list = imgui.get_window_draw_list()
            ruler_col = imgui.get_color_u32(self._theme_color("timeline_ruler"))
            text_col = imgui.get_color_u32(imgui.Col_.text_disabled)
            draw_list.add_line(
                imgui.ImVec2(origin.x, origin.y + TIMELINE_RULER_HEIGHT - 1.0),
                imgui.ImVec2(origin.x + draw_w, origin.y + TIMELINE_RULER_HEIGHT - 1.0),
                ruler_col,
                1.0,
            )

            if spans:
                step = pick_ruler_tick_step(
                    TIMELINE_DEFAULT_PX_PER_SEC * doc.timeline_zoom
                )
                total_t = spans[-1].end_time
                t = 0.0
                while t <= total_t + 1e-5:
                    tx = origin.x + time_to_timeline_x(spans, t)
                    draw_list.add_line(
                        imgui.ImVec2(tx, origin.y + TIMELINE_RULER_HEIGHT - 8.0),
                        imgui.ImVec2(tx, origin.y + TIMELINE_RULER_HEIGHT - 1.0),
                        ruler_col,
                        1.0,
                    )
                    draw_list.add_text(
                        imgui.ImVec2(tx + 3.0, origin.y + 2.0),
                        text_col,
                        f"{t:.2f}s",
                    )
                    t += step

            track_top = origin.y + TIMELINE_RULER_HEIGHT + 4.0
            track_h = max(68.0, imgui.get_content_region_avail().y - 8.0)
            assets = self._assets

            if not spans:
                imgui.set_cursor_screen_pos(
                    imgui.ImVec2(origin.x + 12.0, track_top + 16.0)
                )
                widgets.disabled_text(
                    "No frames in this clip. Click '+ Add Frames...' to add sprites."
                )
            else:
                for span in spans:
                    self._draw_frame_block(
                        doc,
                        clip,
                        span,
                        assets=assets,
                        origin_x=origin.x,
                        top_y=track_top,
                        height=track_h,
                    )

            if spans:
                ph_x = origin.x + time_to_timeline_x(spans, doc.playhead_time)
                ph_col = imgui.get_color_u32(self._theme_color("timeline_playhead"))
                draw_list.add_triangle_filled(
                    imgui.ImVec2(ph_x - 6.0, origin.y + 2.0),
                    imgui.ImVec2(ph_x + 6.0, origin.y + 2.0),
                    imgui.ImVec2(ph_x, origin.y + 12.0),
                    ph_col,
                )
                draw_list.add_line(
                    imgui.ImVec2(ph_x, origin.y + 10.0),
                    imgui.ImVec2(ph_x, track_top + track_h),
                    ph_col,
                    2.0,
                )

            imgui.set_cursor_screen_pos(
                imgui.ImVec2(origin.x + total_content_w, track_top + track_h)
            )
            imgui.dummy(imgui.ImVec2(1.0, 1.0))

    def _draw_frame_block(
        self,
        doc: AnimationDocument,
        clip: AnimationClipEntry,
        span: TimelineBlockSpan,
        *,
        assets: AssetService,
        origin_x: float,
        top_y: float,
        height: float,
    ) -> None:
        frame = clip.frames[span.index]
        is_selected = span.index == doc.selected_frame_index
        tex = assets.try_get_asset(frame.asset_id) if assets is not None else None
        is_missing = tex is None

        x0 = origin_x + span.x
        y0 = top_y
        x1 = x0 + span.width
        y1 = y0 + height

        draw_list = imgui.get_window_draw_list()
        bg_token = (
            "timeline_frame_missing"
            if is_missing
            else ("timeline_frame_selected" if is_selected else "timeline_frame")
        )
        draw_list.add_rect_filled(
            imgui.ImVec2(x0, y0),
            imgui.ImVec2(x1, y1),
            imgui.get_color_u32(self._theme_color(bg_token)),
            4.0,
        )
        border_col = imgui.get_color_u32(
            self._theme_color("error")
            if is_missing
            else (imgui.Col_.button_active if is_selected else imgui.Col_.border)
        )
        draw_list.add_rect(
            imgui.ImVec2(x0, y0),
            imgui.ImVec2(x1, y1),
            border_col,
            rounding=4.0,
            flags=0,
            thickness=2.0 if is_selected else 1.0,
        )

        with theme.id_scope(f"frame_{span.index}"):
            imgui.set_cursor_screen_pos(imgui.ImVec2(x0, y0))
            imgui.set_next_item_allow_overlap()
            if imgui.invisible_button("##blk", imgui.ImVec2(span.width, height)):
                doc.is_playing = False
                doc.select_frame(span.index, sync_playhead=True)

            mouse_pos = imgui.get_io().mouse_pos
            in_block = x0 <= mouse_pos.x <= x1 and y0 <= mouse_pos.y <= y1
            hovered = imgui.is_item_hovered() or (
                in_block
                and imgui.is_window_hovered(int(imgui.HoveredFlags_.child_windows))
            )
            text_utils.set_tooltip(
                f"#{span.index + 1} {frame.asset_id}\n"
                f"Duration: {span.duration:.3f}s"
                + (" (inherited)" if frame.duration is None else "")
            )

            if tex is not None:
                rect_override = effective_source_rect(clip, frame)
                uv0, uv1, sw, sh = compute_texture_uvs(tex, rect_override)
                scale = min(THUMB_SIZE / sw, THUMB_SIZE / sh)
                tw = max(1.0, sw * scale)
                th = max(1.0, sh * scale)
                tx = x0 + (span.width - tw) * 0.5
                ty = y0 + 20.0 + (THUMB_SIZE - th) * 0.5
                draw_list.add_image(
                    imgui.ImTextureRef(tex.raw_texture.id),
                    imgui.ImVec2(tx, ty),
                    imgui.ImVec2(tx + tw, ty + th),
                    uv0,
                    uv1,
                )

            text_col = imgui.get_color_u32(imgui.Col_.text)
            muted_col = imgui.get_color_u32(imgui.Col_.text_disabled)
            draw_list.add_text(
                imgui.ImVec2(x0 + 5.0, y0 + 3.0),
                text_col,
                f"#{span.index + 1}",
            )

            dur_label = (
                f"{span.duration:.2f}s (def)"
                if frame.duration is None
                else f"{span.duration:.2f}s"
            )
            dur_w = imgui.calc_text_size(dur_label).x
            if dur_w <= span.width - 10.0:
                draw_list.add_text(
                    imgui.ImVec2(x0 + 5.0, y1 - 18.0),
                    muted_col if frame.duration is None else text_col,
                    dur_label,
                )

            if is_selected or hovered:
                btn_y = y0 + 2.0
                if span.index > 0:
                    imgui.set_cursor_screen_pos(imgui.ImVec2(x1 - 36.0, btn_y))
                    if imgui.small_button("<"):
                        self._history.execute(
                            MoveFrameCommand(doc, clip.name, span.index, -1)
                        )
                if span.index < len(clip.frames) - 1:
                    imgui.set_cursor_screen_pos(imgui.ImVec2(x1 - 18.0, btn_y))
                    if imgui.small_button(">"):
                        self._history.execute(
                            MoveFrameCommand(doc, clip.name, span.index, 1)
                        )

    def _theme_color(self, token: str) -> imgui.ImVec4:
        rgba = self.ctx.global_.ui.color_float(self.ctx.global_.theme, token)
        return imgui.ImVec4(*rgba)
