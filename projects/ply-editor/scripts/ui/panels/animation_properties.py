"""Right sidebar inspector for :class:`AnimationDocument`."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from imgui_bundle import imgui

from scripts.core.commands.animation_commands import (
    AddClipCommand,
    DeleteClipCommand,
    DuplicateClipCommand,
    RenameClipCommand,
    SetAnimationGroupCommand,
    SetClipPropertyCommand,
    SetFramePropertyCommand,
)
from scripts.core.models.animation_document import (
    DEFAULT_FRAME_DURATION,
    AnimationClipEntry,
    AnimationDocument,
    AnimationFrameEntry,
    Rect4i,
    effective_frame_duration,
    effective_source_rect,
)
from scripts.core.models.asset_document import GridParams
from scripts.ui import widgets
from scripts.ui.framework import icons, text_utils, theme
from scripts.ui.modals.asset_picker import AssetPickerModal
from scripts.ui.modals.grid_frame_picker import GridFramePickerModal
from scripts.ui.panels.base import Panel

if TYPE_CHECKING:
    import plyunit
    from scripts.services.assets import AssetService
    from scripts.services.history import HistoryService
    from scripts.services.metadata import MetadataService
    from scripts.services.project import ProjectService

__all__ = ("AnimationProperties",)

CLIP_LIST_HEIGHT: Final[float] = 150.0


def _rect4i_editor(
    label_prefix: str,
    rect: Rect4i,
) -> tuple[bool, Rect4i, bool, bool]:
    """Draw compact X/Y/W/H inputs.

    Returns ``(changed, new_rect, activated, deactivated)``.
    """
    x, y, w, h = rect
    changed = False
    activated = False
    deactivated = False

    avail = imgui.get_content_region_avail().x
    cell_w = max(48.0, (avail - imgui.get_style().item_spacing.x) * 0.5 - 24.0)

    imgui.set_next_item_width(cell_w)
    cx, nx = imgui.input_int(f"X##{label_prefix}", x, 0, 0)
    activated = activated or imgui.is_item_activated()
    deactivated = deactivated or imgui.is_item_deactivated()
    if cx:
        x = nx
        changed = True

    imgui.same_line()
    imgui.set_next_item_width(cell_w)
    cy, ny = imgui.input_int(f"Y##{label_prefix}", y, 0, 0)
    activated = activated or imgui.is_item_activated()
    deactivated = deactivated or imgui.is_item_deactivated()
    if cy:
        y = ny
        changed = True

    imgui.set_next_item_width(cell_w)
    cw, nw = imgui.input_int(f"W##{label_prefix}", w, 0, 0)
    activated = activated or imgui.is_item_activated()
    deactivated = deactivated or imgui.is_item_deactivated()
    if cw:
        w = max(1, nw)
        changed = True

    imgui.same_line()
    imgui.set_next_item_width(cell_w)
    ch, nh = imgui.input_int(f"H##{label_prefix}", h, 0, 0)
    activated = activated or imgui.is_item_activated()
    deactivated = deactivated or imgui.is_item_deactivated()
    if ch:
        h = max(1, nh)
        changed = True

    return changed, (x, y, w, h), activated, deactivated


class AnimationProperties(Panel):
    """Inspector panel for animation file, clips, and selected frame."""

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
        self._confirm = widgets.ConfirmModal("anim_confirm_modal")
        self._rename = widgets.InlineRename("anim_clip_rename")
        self._picker = AssetPickerModal("##prop_asset_picker", assets=assets)
        self._grid_picker = GridFramePickerModal(
            "##prop_grid_frame_picker",
            assets=assets,
            project=ctx,
        )
        self._last_doc_id: int | None = None

    def _begin_gesture(self) -> None:
        self._history.begin_gesture()

    def _end_gesture(self) -> None:
        if self._history.in_gesture:
            self._history.end_gesture()

    def draw(self) -> None:
        doc = self.ctx.workspace.active
        if not isinstance(doc, AnimationDocument):
            return

        doc_id = id(doc)
        if doc_id != self._last_doc_id:
            self._last_doc_id = doc_id
            self._confirm.reset()
            self._rename.cancel()

        self._draw_file_section(doc)
        imgui.separator()
        self._draw_clips_section(doc)

        clip = doc.active_clip
        if clip is not None:
            imgui.separator()
            self._draw_clip_properties(doc, clip)

            frame = doc.selected_frame
            if frame is not None:
                imgui.separator()
                self._draw_frame_properties(doc, clip, frame)

        self._confirm.draw()
        self._picker.draw()
        self._grid_picker.draw()

    def _draw_file_section(self, doc: AnimationDocument) -> None:
        if not imgui.collapsing_header(
            "Animation File", int(imgui.TreeNodeFlags_.default_open)
        ):
            return

        group_val = doc.group or ""
        changed, next_group = imgui.input_text("Group##anim_group", group_val)
        if imgui.is_item_activated():
            self._begin_gesture()
        if changed:
            cleaned = next_group.strip()
            new_group = cleaned if cleaned else None
            self._history.execute(SetAnimationGroupCommand(doc, doc.group, new_group))
        if imgui.is_item_deactivated():
            self._end_gesture()

        path_text = str(doc.file_path) if doc.file_path is not None else "(unsaved)"
        with theme.muted_text():
            imgui.text_wrapped(f"Path: {path_text}")
            imgui.text_unformatted(f"Total clips: {len(doc.clips)}")

    def _draw_clips_section(self, doc: AnimationDocument) -> None:
        if not imgui.collapsing_header("Clips", int(imgui.TreeNodeFlags_.default_open)):
            return

        if widgets.button(
            f"{icons.ADD} New Clip", tooltip="Create a new animation clip"
        ):
            self._history.execute(AddClipCommand(doc))

        imgui.same_line()
        active_name = doc.active_clip_name
        has_active = active_name is not None and active_name in doc.clips
        with theme.disabled(not has_active):
            if (
                widgets.icon_button(
                    icons.DUPLICATE,
                    id_suffix="clip_dup",
                    tooltip="Duplicate active clip",
                )
                and active_name is not None
            ):
                self._history.execute(DuplicateClipCommand(doc, active_name))

            imgui.same_line()
            if (
                widgets.icon_button(
                    icons.EDIT,
                    id_suffix="clip_ren",
                    tooltip="Rename active clip",
                )
                and active_name is not None
            ):
                self._rename.start(active_name, active_name)

            imgui.same_line()
            if (
                widgets.icon_button(
                    icons.DELETE,
                    id_suffix="clip_del",
                    tooltip="Delete active clip",
                )
                and active_name is not None
            ):
                target = active_name

                def _confirm_delete() -> None:
                    self._history.execute(DeleteClipCommand(doc, target))

                self._confirm.open(
                    "Delete Clip",
                    f"Delete animation clip '{target}'?",
                    "Delete",
                    _confirm_delete,
                )

        with widgets.bordered_child("##anim_clips_list", height=CLIP_LIST_HEIGHT):
            if not doc.clips:
                widgets.disabled_text("No clips yet.")
            else:
                for clip_name, clip in list(doc.clips.items()):
                    with theme.id_scope(clip_name):
                        if self._rename.is_editing(clip_name):
                            committed = self._rename.draw_input()
                            ok, new_name = self._rename.resolve(committed=committed)
                            if ok and new_name:
                                self._history.execute(
                                    RenameClipCommand(doc, clip_name, new_name)
                                )
                            continue

                        is_selected = clip_name == doc.active_clip_name
                        label = f"{clip_name} ({len(clip.frames)}f)##clip_{clip_name}"
                        clicked, _ = imgui.selectable(
                            label,
                            is_selected,
                            int(imgui.SelectableFlags_.allow_double_click),
                        )
                        if clicked:
                            doc.select_clip(clip_name)
                            if imgui.is_mouse_double_clicked(0):
                                self._rename.start(clip_name, clip_name)

    def _set_clip_field(
        self,
        doc: AnimationDocument,
        clip: AnimationClipEntry,
        field_name: str,
        new_value: object,
        *,
        standalone_push: bool = True,
    ) -> None:
        old_value = getattr(clip, field_name)
        self._history.execute(
            SetClipPropertyCommand(doc, clip.name, field_name, old_value, new_value)
        )

    def _set_frame_field(
        self,
        doc: AnimationDocument,
        clip: AnimationClipEntry,
        frame_index: int,
        field_name: str,
        new_value: object,
        *,
        standalone_push: bool = True,
    ) -> None:
        frame = clip.frames[frame_index]
        old_value = getattr(frame, field_name)
        self._history.execute(
            SetFramePropertyCommand(
                doc, clip.name, frame_index, field_name, old_value, new_value
            )
        )

    def _draw_clip_properties(
        self, doc: AnimationDocument, clip: AnimationClipEntry
    ) -> None:
        if not imgui.collapsing_header(
            f"Clip: {clip.name}", int(imgui.TreeNodeFlags_.default_open)
        ):
            return

        c_loop, v_loop = imgui.checkbox("Loop##clip_loop", clip.loop)
        if c_loop:
            self._set_clip_field(doc, clip, "loop", v_loop)

        imgui.same_line()
        c_paused, v_paused = imgui.checkbox("Paused##clip_paused", clip.paused)
        if c_paused:
            self._set_clip_field(doc, clip, "paused", v_paused)

        c_speed, v_speed = imgui.input_float(
            "Speed##clip_speed", clip.speed, 0.1, 0.5, "%.2f"
        )
        if imgui.is_item_activated():
            self._begin_gesture()
        if c_speed:
            self._set_clip_field(
                doc, clip, "speed", max(0.01, float(v_speed)), standalone_push=False
            )
        if imgui.is_item_deactivated():
            self._end_gesture()

        c_dur, v_dur = imgui.input_float(
            "Default Duration##clip_def_dur",
            clip.default_duration,
            0.01,
            0.1,
            "%.3f",
        )
        if imgui.is_item_activated():
            self._begin_gesture()
        if c_dur:
            self._set_clip_field(
                doc,
                clip,
                "default_duration",
                max(0.001, float(v_dur)),
                standalone_push=False,
            )
        if imgui.is_item_deactivated():
            self._end_gesture()

        has_def_rect = clip.default_source_rect is not None
        c_has_rect, v_has_rect = imgui.checkbox(
            "Default Source Rect##clip_has_def_rect", has_def_rect
        )
        if c_has_rect:
            self._set_clip_field(
                doc,
                clip,
                "default_source_rect",
                (0, 0, 16, 16) if v_has_rect else None,
            )

        if clip.default_source_rect is not None:
            r_changed, new_rect, r_act, r_deact = _rect4i_editor(
                "clip_def_rect", clip.default_source_rect
            )
            if r_act:
                self._begin_gesture()
            if r_changed:
                self._set_clip_field(
                    doc, clip, "default_source_rect", new_rect, standalone_push=False
                )
            if r_deact:
                self._end_gesture()

    def _draw_frame_properties(
        self,
        doc: AnimationDocument,
        clip: AnimationClipEntry,
        frame: AnimationFrameEntry,
    ) -> None:
        idx = doc.selected_frame_index
        if not imgui.collapsing_header(
            f"Frame #{idx + 1}", int(imgui.TreeNodeFlags_.default_open)
        ):
            return

        pick_w = widgets.button_width("Pick...")
        avail_w = imgui.get_content_region_avail().x
        input_w = max(80.0, avail_w - pick_w - imgui.get_style().item_spacing.x)
        imgui.set_next_item_width(input_w)
        c_aid, v_aid = imgui.input_text("##frame_asset_id", frame.asset_id)
        if imgui.is_item_activated():
            self._begin_gesture()
        if c_aid:
            self._set_frame_field(
                doc, clip, idx, "asset_id", v_aid.strip(), standalone_push=False
            )
        if imgui.is_item_deactivated():
            self._end_gesture()

        imgui.same_line()
        if widgets.button("Pick...", tooltip="Choose texture asset"):

            def _on_pick_single(selected: list[str]) -> None:
                active = self.ctx.workspace.active
                if (
                    isinstance(active, AnimationDocument)
                    and active.active_clip is not None
                    and active.selected_frame is not None
                    and selected
                ):
                    self._set_frame_field(
                        active,
                        active.active_clip,
                        active.selected_frame_index,
                        "asset_id",
                        selected[0],
                    )

            self._picker.open(
                "single", _on_pick_single, initial_asset_id=frame.asset_id
            )

        has_dur = frame.duration is not None
        c_ovr_dur, v_ovr_dur = imgui.checkbox(
            "Override duration##frame_ovr_dur", has_dur
        )
        if c_ovr_dur:
            self._set_frame_field(
                doc, clip, idx, "duration", clip.default_duration if v_ovr_dur else None
            )

        eff_dur = effective_frame_duration(clip, frame)
        with theme.disabled(not has_dur):
            c_fdur, v_fdur = imgui.input_float(
                "Duration (s)##frame_dur",
                eff_dur if eff_dur > 0.0 else DEFAULT_FRAME_DURATION,
                0.01,
                0.1,
                "%.3f",
            )
            if imgui.is_item_activated():
                self._begin_gesture()
            if c_fdur and has_dur:
                self._set_frame_field(
                    doc,
                    clip,
                    idx,
                    "duration",
                    max(0.001, float(v_fdur)),
                    standalone_push=False,
                )
            if imgui.is_item_deactivated():
                self._end_gesture()

        assets = self._assets
        tex = assets.try_get_asset(frame.asset_id) if assets is not None else None

        has_rect = frame.source_rect is not None
        c_ovr_rect, v_ovr_rect = imgui.checkbox(
            "Override source_rect##frame_ovr_rect", has_rect
        )
        if c_ovr_rect:
            self._set_frame_field(
                doc,
                clip,
                idx,
                "source_rect",
                self._default_frame_rect(clip, frame) if v_ovr_rect else None,
            )

        grid_btn_label = f"{icons.GRID} Grid...##frame_pick_grid"
        grid_btn_w = widgets.button_width(f"{icons.GRID} Grid...")
        remaining_on_row = (
            imgui.get_content_region_avail().x
            - imgui.get_item_rect_size().x
            - imgui.get_style().item_spacing.x
        )
        if remaining_on_row > grid_btn_w + 4.0:
            widgets.align_right(grid_btn_w, same_line=True)
        with theme.disabled(tex is None):
            if widgets.button(
                grid_btn_label,
                tooltip=(
                    "Pick source_rect from a spritesheet grid"
                    if tex is not None
                    else "Asset texture is not loaded"
                ),
            ):
                saved_grid = (
                    self._metadata.get_animation_asset_grid(
                        doc.file_path, frame.asset_id, session_id=doc.session_id
                    )
                    or GridParams()
                )

                def _on_single_grid_confirm(
                    chosen_asset_id: str,
                    rects: list[Rect4i],
                    grid: GridParams,
                    _duration: float | None,
                ) -> None:
                    active = self.ctx.workspace.active
                    if (
                        isinstance(active, AnimationDocument)
                        and active.active_clip is not None
                        and active.selected_frame is not None
                        and rects
                    ):
                        self._metadata.set_animation_asset_grid(
                            active.file_path,
                            chosen_asset_id,
                            grid,
                            session_id=active.session_id,
                        )
                        self._set_frame_field(
                            active,
                            active.active_clip,
                            active.selected_frame_index,
                            "source_rect",
                            rects[0],
                        )

                self._grid_picker.open(
                    "single",
                    asset_id=frame.asset_id,
                    initial_grid=saved_grid,
                    default_duration=effective_frame_duration(clip, frame),
                    initial_source_rect=effective_source_rect(clip, frame),
                    on_confirm=_on_single_grid_confirm,
                )
        if tex is None:
            text_utils.set_tooltip("Asset texture is not loaded")

        if frame.source_rect is not None:
            r_changed, new_rect, r_act, r_deact = _rect4i_editor(
                "frame_rect", frame.source_rect
            )
            if r_act:
                self._begin_gesture()
            if r_changed:
                self._set_frame_field(
                    doc, clip, idx, "source_rect", new_rect, standalone_push=False
                )
            if r_deact:
                self._end_gesture()

        if tex is None:
            with theme.error_text():
                imgui.text_wrapped(f"Missing asset_id: '{frame.asset_id}'")
        else:
            eff_rect = effective_source_rect(clip, frame) or tex.source_rect
            with theme.muted_text():
                imgui.text_unformatted(
                    f"Texture: {tex.raw_texture.width}x{tex.raw_texture.height}"
                )
                imgui.text_unformatted(
                    f"Effective rect: [{int(eff_rect[0])}, {int(eff_rect[1])}, "
                    f"{int(eff_rect[2])}, {int(eff_rect[3])}]"
                )

    def _default_frame_rect(
        self, clip: AnimationClipEntry, frame: AnimationFrameEntry
    ) -> Rect4i:
        if clip.default_source_rect is not None:
            return clip.default_source_rect
        assets = self._assets
        if assets is not None:
            tex = assets.try_get_asset(frame.asset_id)
            if tex is not None:
                sx, sy, sw, sh = tex.source_rect
                return (int(sx), int(sy), int(sw), int(sh))
        return (0, 0, 16, 16)
