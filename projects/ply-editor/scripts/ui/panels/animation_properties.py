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
from scripts.ui import widgets
from scripts.ui.framework import icons, theme
from scripts.ui.modals.asset_picker import AssetPickerModal
from scripts.ui.panels.base import Panel

if TYPE_CHECKING:
    import plyunit
    from scripts.services.asset_service import AssetService
    from scripts.services.history_service import HistoryService
    from scripts.services.project_service import ProjectService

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
        assets: AssetService | None = None,
        history: HistoryService | None = None,
    ) -> None:
        super().__init__(ctx, bus)
        self._assets = assets
        self._history = history
        self._confirm = widgets.ConfirmModal("anim_confirm_modal")
        self._rename = widgets.InlineRename("anim_clip_rename")
        self._picker = AssetPickerModal("##prop_asset_picker", assets=assets)
        self._last_doc_id: int | None = None

    def bind_services(
        self, *, assets: AssetService | None, history: HistoryService | None
    ) -> None:
        """Explicitly inject service references outside the draw loop."""
        self._assets = assets
        self._history = history
        self._picker.bind_assets(assets)

    def _begin_gesture(self, doc: AnimationDocument) -> None:
        if self._history is not None:
            self._history.begin_gesture()
        else:
            doc.push_undo()

    def _end_gesture(self) -> None:
        if self._history is not None and self._history.in_gesture:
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

    def _draw_file_section(self, doc: AnimationDocument) -> None:
        if not imgui.collapsing_header(
            "Animation File", int(imgui.TreeNodeFlags_.default_open)
        ):
            return

        group_val = doc.group or ""
        changed, next_group = imgui.input_text("Group##anim_group", group_val)
        if imgui.is_item_activated():
            self._begin_gesture(doc)
        if changed:
            cleaned = next_group.strip()
            new_group = cleaned if cleaned else None
            if self._history is not None:
                self._history.execute(
                    SetAnimationGroupCommand(doc, doc.group, new_group)
                )
            else:
                doc.group = new_group
                doc.mark_dirty()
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
            if self._history is not None:
                self._history.execute(AddClipCommand(doc))
            else:
                doc.add_clip()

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
                if self._history is not None:
                    self._history.execute(DuplicateClipCommand(doc, active_name))
                else:
                    doc.duplicate_clip(active_name)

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
                    if self._history is not None:
                        self._history.execute(DeleteClipCommand(doc, target))
                    else:
                        doc.delete_clip(target)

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
                                if self._history is not None:
                                    self._history.execute(
                                        RenameClipCommand(doc, clip_name, new_name)
                                    )
                                else:
                                    doc.rename_clip(clip_name, new_name)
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
        if self._history is not None:
            self._history.execute(
                SetClipPropertyCommand(doc, clip.name, field_name, old_value, new_value)
            )
        else:
            if standalone_push:
                doc.push_undo()
            setattr(clip, field_name, new_value)
            doc.mark_dirty()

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
        if self._history is not None:
            self._history.execute(
                SetFramePropertyCommand(
                    doc, clip.name, frame_index, field_name, old_value, new_value
                )
            )
        else:
            if standalone_push:
                doc.push_undo()
            setattr(frame, field_name, new_value)
            doc.mark_dirty()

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
            self._begin_gesture(doc)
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
            self._begin_gesture(doc)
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
                self._begin_gesture(doc)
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
            self._begin_gesture(doc)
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
                self._begin_gesture(doc)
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

        if frame.source_rect is not None:
            r_changed, new_rect, r_act, r_deact = _rect4i_editor(
                "frame_rect", frame.source_rect
            )
            if r_act:
                self._begin_gesture(doc)
            if r_changed:
                self._set_frame_field(
                    doc, clip, idx, "source_rect", new_rect, standalone_push=False
                )
            if r_deact:
                self._end_gesture()

        assets = self._assets
        tex = assets.try_get_asset(frame.asset_id) if assets is not None else None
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
