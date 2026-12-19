"""Right sidebar inspector for image and spritesheet documents."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from functools import partial
from typing import TYPE_CHECKING, Any, Final

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.commands.asset_commands import (
    SetAssetDisplayNameCommand,
    SetAssetIdCommand,
    SetAssetTypeCommand,
)
from scripts.core.commands.region_commands import (
    RemoveRegionCommand,
    RenameRegionCommand,
)
from scripts.core.models.asset_document import GridParams, ImageDocument
from scripts.core.models.texture_params import (
    TEXTURE_FILTER_OPTIONS,
    TEXTURE_WRAP_OPTIONS,
    TextureParams,
)
from scripts.core.models.ui import StatusType
from scripts.ui import widgets
from scripts.ui.framework import icons, theme
from scripts.ui.framework.text_utils import set_tooltip
from scripts.ui.panels.base import Panel

if TYPE_CHECKING:
    import plyunit
    from scripts.services.asset_service import AssetService
    from scripts.services.history_service import HistoryService
    from scripts.services.project_service import ProjectService

__all__ = ("AssetProperties",)

logger = logging.getLogger(__name__)

LABEL_COLUMN_EM: Final[float] = 6.0
REGION_LIST_MAX_HEIGHT: Final[float] = 240.0
CONFIRM_BUTTON_WIDTH: Final[float] = 110.0
CONFIRM_WRAP_EM: Final[float] = 24.0

GRID_FIELDS: Final[tuple[tuple[str, str, str, int], ...]] = (
    ("Cell size", "cell_width", "cell_height", 1),
    ("Offset", "offset_x", "offset_y", 0),
    ("Spacing", "spacing_x", "spacing_y", 0),
    ("Margin", "margin_x", "margin_y", 0),
)

TEXTURE_FILTER_LABELS: Final[list[str]] = [label for label, _ in TEXTURE_FILTER_OPTIONS]
TEXTURE_WRAP_LABELS: Final[list[str]] = [label for label, _ in TEXTURE_WRAP_OPTIONS]


def _enum_option_index(value: int, options: tuple[tuple[str, Any], ...]) -> int:
    for index, (_, member) in enumerate(options):
        if int(member) == value:
            return index
    return 0


def _color_to_floats(color: tuple[int, int, int, int]) -> list[float]:
    return [max(0.0, min(1.0, channel / 255.0)) for channel in color]


def _floats_to_color(values: Sequence[float]) -> tuple[int, int, int, int]:
    r, g, b, a = (max(0, min(255, round(channel * 255.0))) for channel in values[:4])
    return (r, g, b, a)


class AssetProperties(Panel):
    """Properties panel for the active image or spritesheet document."""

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
        self.status: str = ""
        self._bound_doc: ImageDocument | None = None
        self._rename = widgets.InlineRename("region_rename")
        self._confirm = widgets.ConfirmModal(
            "asset_confirm",
            button_width=CONFIRM_BUTTON_WIDTH,
            wrap_em=CONFIRM_WRAP_EM,
        )
        self._reset_state(None)

    def bind_services(
        self, *, assets: AssetService | None, history: HistoryService | None
    ) -> None:
        """Explicitly inject service references outside the draw loop."""
        self._assets = assets
        self._history = history

    @property
    def document(self) -> ImageDocument | None:
        doc = self.ctx.workspace.active
        return doc if isinstance(doc, ImageDocument) else None

    def _reset_state(self, doc: ImageDocument | None) -> None:
        self.status = ""
        self._bound_doc = doc

        self._id_text: str = doc.asset_id if doc is not None else ""
        self._id_editing: bool = False
        self._last_asset_id: str = doc.asset_id if doc is not None else ""
        self._name_text: str = doc.title if doc is not None else ""
        self._name_editing: bool = False

        self._rename.cancel()
        self._confirm.reset()

        self._last_selected: int = -2
        self._scroll_pending: bool = False

        self._texture_applied: TextureParams = (
            doc.texture_property.copy() if doc is not None else TextureParams()
        )
        self._texture_draft: TextureParams = self._texture_applied.copy()

    def _select_region(self, index: int) -> None:
        self.bus.publish(events.REGION_SELECTED, index)

    def draw(self) -> None:
        doc = self.document
        if doc is not self._bound_doc:
            self._reset_state(doc)

        if doc is None:
            msg = "No image or spritesheet is open."
            avail = imgui.get_content_region_avail()
            text_size = imgui.calc_text_size(msg)
            cursor = imgui.get_cursor_pos()
            imgui.set_cursor_pos(
                imgui.ImVec2(
                    cursor.x + max(0.0, (avail.x - text_size.x) * 0.5),
                    cursor.y + max(0.0, (avail.y - text_size.y) * 0.45),
                )
            )
            imgui.text_disabled(msg)
            return

        self._draw_header(doc)
        imgui.separator()
        self._draw_type_switch(doc)

        if doc.is_spritesheet:
            imgui.separator()
            self._draw_grid(doc)
            imgui.separator()
            self._draw_region_list(doc)

        imgui.separator()
        self._draw_texture_properties(doc)

        if widgets.status_banner(self.status):
            self.status = ""
        self._confirm.draw()

    def _draw_header(self, doc: ImageDocument) -> None:
        imgui.text(doc.image_path.name)
        if doc.is_spritesheet:
            imgui.text_disabled(f"Spritesheet - {len(doc.regions)} region(s)")
        else:
            imgui.text_disabled("Standalone image")

        if not imgui.collapsing_header("Asset", int(imgui.TreeNodeFlags_.default_open)):
            return

        assets = self._assets
        if doc.asset_id != self._last_asset_id:
            if not self._id_editing:
                self._id_text = doc.asset_id
            self._last_asset_id = doc.asset_id
        new_id = self._id_text.strip()
        id_error = ""
        if new_id != doc.asset_id:
            if not new_id:
                id_error = "Asset ID cannot be empty."
            elif assets is not None and assets.is_asset_id_exists(new_id):
                id_error = "This Asset ID is already in use."
        can_apply = new_id != doc.asset_id and not id_error and assets is not None
        apply_clicked = False

        with widgets.form_table("##asset_form", label_em=LABEL_COLUMN_EM) as opened:
            if opened:
                with widgets.form_row("Asset ID"):
                    _, self._id_text = imgui.input_text("##asset_id", self._id_text)
                    self._id_editing = imgui.is_item_active()

                if id_error:
                    widgets.form_error_row(id_error)
                elif new_id != doc.asset_id:
                    imgui.table_next_row()
                    imgui.table_next_column()
                    imgui.table_next_column()
                    with (
                        theme.disabled(not can_apply),
                        theme.primary_button(),
                    ):
                        apply_clicked = imgui.button("Apply Asset ID")

                with widgets.form_row("Name"):
                    if not self._name_editing:
                        self._name_text = doc.title
                    _, self._name_text = imgui.input_text(
                        "##display_name", self._name_text
                    )
                    self._name_editing = imgui.is_item_active()
                    if imgui.is_item_deactivated_after_edit():
                        cleaned = self._name_text.strip()
                        if cleaned and cleaned != doc.asset_name:
                            if self._history is not None:
                                self._history.execute(
                                    SetAssetDisplayNameCommand(
                                        doc, doc.asset_name, cleaned
                                    )
                                )
                            else:
                                doc.set_display_name(cleaned)

        if apply_clicked:
            self._confirm.open(
                "Change Asset ID",
                f"Change the Asset ID from '{doc.asset_id}' to '{new_id}'?\n"
                "Anything that references the old ID may be affected.",
                "Change",
                partial(self._change_asset_id, doc, new_id),
            )

    def _draw_type_switch(self, doc: ImageDocument) -> None:
        if not imgui.collapsing_header("Type", int(imgui.TreeNodeFlags_.default_open)):
            return
        is_sheet = doc.is_spritesheet

        if imgui.radio_button("Standalone image", not is_sheet) and is_sheet:
            if doc.regions:
                self._confirm.open(
                    "Convert to Standalone Image",
                    f"This asset has {len(doc.regions)} region(s).\n"
                    "They will be kept as a backup and restored if you switch "
                    "back to a spritesheet.",
                    "Convert",
                    partial(self._convert_to_image, doc),
                )
            else:
                self._convert_to_image(doc)

        imgui.same_line()
        if imgui.radio_button("Spritesheet", is_sheet) and not is_sheet:
            if self._history is not None:
                self._history.execute(SetAssetTypeCommand(doc, "image", "spritesheet"))
            else:
                doc.set_asset_type("spritesheet")
            restored = len(doc.regions)
            self.status = (
                f"Restored {restored} region(s) from backup."
                if restored
                else "Click a grid cell on the canvas to create a region."
            )

    def _draw_grid(self, doc: ImageDocument) -> None:
        if not imgui.collapsing_header("Grid", int(imgui.TreeNodeFlags_.default_open)):
            return

        grid = doc.grid
        widgets.disabled_text(
            "A selection aid only: it never creates or moves regions. "
            "All values are in pixels.",
            wrapped=True,
        )

        cell_width = grid.cell_width
        cell_height = grid.cell_height
        offset_x = grid.offset_x
        offset_y = grid.offset_y
        spacing_x = grid.spacing_x
        spacing_y = grid.spacing_y
        margin_x = grid.margin_x
        margin_y = grid.margin_y
        snap = grid.snap
        changed_any = False

        with widgets.form_table("##grid_form", label_em=LABEL_COLUMN_EM) as opened:
            if opened:
                for label, name_x, name_y, minimum in GRID_FIELDS:
                    with widgets.form_row(label):
                        changed, values = imgui.input_int2(
                            f"##{name_x}",
                            [getattr(grid, name_x), getattr(grid, name_y)],
                        )
                        if changed:
                            vx = max(minimum, values[0])
                            vy = max(minimum, values[1])
                            if name_x == "cell_width":
                                cell_width, cell_height = vx, vy
                            elif name_x == "offset_x":
                                offset_x, offset_y = vx, vy
                            elif name_x == "spacing_x":
                                spacing_x, spacing_y = vx, vy
                            elif name_x == "margin_x":
                                margin_x, margin_y = vx, vy
                            changed_any = True

                with widgets.form_row("Snap", stretch_width=False):
                    changed, next_snap = imgui.checkbox("Snap to grid", grid.snap)
                    if changed:
                        snap = next_snap
                        changed_any = True
                    set_tooltip(
                        "On: resizing a region snaps to grid cells.\n"
                        "Off: free, per pixel."
                    )

        if changed_any:
            updated = GridParams(
                cell_width=cell_width,
                cell_height=cell_height,
                offset_x=offset_x,
                offset_y=offset_y,
                spacing_x=spacing_x,
                spacing_y=spacing_y,
                margin_x=margin_x,
                margin_y=margin_y,
                snap=snap,
                width=grid.width,
                height=grid.height,
            )
            self.bus.publish(events.ASSET_GRID_CHANGE_REQUESTED, updated)

    def _draw_texture_properties(self, doc: ImageDocument) -> None:
        if not doc.texture_property.matches(self._texture_applied):
            self._texture_applied = doc.texture_property.copy()
            self._texture_draft = doc.texture_property.copy()

        draft = self._texture_draft
        draft_edited = False

        if not imgui.collapsing_header(
            "Texture", int(imgui.TreeNodeFlags_.default_open)
        ):
            return

        with widgets.form_table("##texture_form", label_em=LABEL_COLUMN_EM) as opened:
            if opened:
                with widgets.form_row("Filter"):
                    filter_idx = _enum_option_index(
                        int(draft.filter), TEXTURE_FILTER_OPTIONS
                    )
                    changed, new_filter_idx = imgui.combo(
                        "##tex_filter", filter_idx, TEXTURE_FILTER_LABELS
                    )
                    if changed:
                        draft.filter = TEXTURE_FILTER_OPTIONS[new_filter_idx][1]
                        draft_edited = True
                    set_tooltip(
                        "Sampling filter mode previewed immediately; saved on Apply."
                    )

                with widgets.form_row("Wrap"):
                    wrap_idx = _enum_option_index(int(draft.wrap), TEXTURE_WRAP_OPTIONS)
                    changed, new_wrap_idx = imgui.combo(
                        "##tex_wrap", wrap_idx, TEXTURE_WRAP_LABELS
                    )
                    if changed:
                        draft.wrap = TEXTURE_WRAP_OPTIONS[new_wrap_idx][1]
                        draft_edited = True
                    set_tooltip(
                        "Texture coordinate wrap mode outside [0, 1]; saved on Apply."
                    )

                with widgets.form_row("Mipmap", stretch_width=False):
                    changed, mipmap = imgui.checkbox("Generate mipmaps", draft.mipmap)
                    if changed:
                        draft.mipmap = mipmap
                        draft_edited = True
                    set_tooltip(
                        "Generate mipmap levels (live preview; saved on Apply)."
                    )

                with widgets.form_row("sRGB", stretch_width=False):
                    changed, srgb = imgui.checkbox("Use sRGB color space", draft.srgb)
                    if changed:
                        draft.srgb = srgb
                        draft_edited = True
                    set_tooltip(
                        "Store the sRGB color-space preference in the asset schema."
                    )

                with widgets.form_row("Premultiply", stretch_width=False):
                    changed, premultiply = imgui.checkbox(
                        "Premultiply alpha", draft.premultiply_alpha
                    )
                    if changed:
                        draft.premultiply_alpha = premultiply
                        draft_edited = True
                    set_tooltip(
                        "Premultiply RGB channels by alpha "
                        "(live preview; saved on Apply)."
                    )

                with widgets.form_row("Color key"):
                    color_flags = int(
                        imgui.ColorEditFlags_.uint8
                        | imgui.ColorEditFlags_.alpha_bar
                        | imgui.ColorEditFlags_.alpha_preview_half
                    )
                    changed, rgba = imgui.color_edit4(
                        "##tex_color_key",
                        _color_to_floats(draft.color_key),
                        color_flags,
                    )
                    if changed:
                        draft.color_key = _floats_to_color(rgba)
                        draft_edited = True
                    set_tooltip(
                        "Pixels matching this RGBA color are replaced with "
                        "transparency (live preview; saved on Apply)."
                    )

        has_changes = not self._texture_draft.matches(doc.texture_property)
        is_default = self._texture_draft.matches(TextureParams())

        if has_changes:
            widgets.disabled_text(
                icons.with_icon(
                    icons.INFO,
                    "Previewing unsaved changes — click Apply to save, "
                    "or Revert to discard.",
                ),
                wrapped=True,
            )

        widgets.vspace(4.0)
        with theme.disabled(not has_changes):
            with theme.primary_button() if has_changes else theme.id_scope("tex_btn"):
                if widgets.button(
                    f"{icons.with_icon(icons.REFRESH, 'Apply')}##apply_texture",
                    tooltip="Save texture settings and reload the texture",
                ):
                    self.bus.publish(
                        events.ASSET_TEXTURE_APPLY_REQUESTED,
                        self._texture_draft.copy(),
                    )
            imgui.same_line()
            if widgets.button(
                "Revert##revert_texture",
                tooltip="Discard preview changes and restore the saved texture",
            ):
                self._texture_draft = doc.texture_property.copy()
                self.bus.publish(events.ASSET_TEXTURE_PREVIEW_CLEARED)
                draft_edited = False

        imgui.same_line()
        with theme.disabled(is_default):
            if widgets.button(
                "Defaults##default_texture",
                tooltip="Preview default texture values (click Apply to save)",
            ):
                self._texture_draft = TextureParams()
                draft_edited = True

        if draft_edited:
            if self._texture_draft.matches(doc.texture_property):
                self.bus.publish(events.ASSET_TEXTURE_PREVIEW_CLEARED)
            else:
                self.bus.publish(
                    events.ASSET_TEXTURE_PREVIEW_REQUESTED,
                    self._texture_draft.copy(),
                )

    def _draw_region_list(self, doc: ImageDocument) -> None:
        regions = doc.regions
        if not imgui.collapsing_header(
            f"Regions ({len(regions)})###asset_regions_header",
            int(imgui.TreeNodeFlags_.default_open),
        ):
            return

        if not regions:
            widgets.disabled_text(
                "No regions yet. Click a grid cell on the canvas to create one.",
                wrapped=True,
            )
            return

        if isinstance(self._rename.active_key, int) and self._rename.active_key >= len(
            regions
        ):
            self._rename.cancel()

        if doc.selected_region != self._last_selected:
            self._scroll_pending = True
            self._last_selected = doc.selected_region

        style = imgui.get_style()
        height = min(
            REGION_LIST_MAX_HEIGHT,
            len(regions) * imgui.get_frame_height_with_spacing()
            + style.window_padding.y * 2,
        )
        rename_width = widgets.button_width("Rename")
        delete_width = widgets.button_width("Delete")

        with widgets.bordered_child("##asset_regions", height=height) as visible:
            if not visible:
                return
            with widgets.table(
                "##region_rows",
                [
                    ("##name", None),
                    ("##rename", rename_width),
                    ("##delete", delete_width),
                ],
                flags=int(imgui.TableFlags_.row_bg),
            ) as table_open:
                if table_open:
                    for index in range(len(regions)):
                        self._draw_region_row(doc, index)

    def _draw_region_row(self, doc: ImageDocument, index: int) -> None:
        region = doc.regions[index]
        start_rename = False

        imgui.table_next_row()
        imgui.table_next_column()
        with theme.id_scope(index):
            if self._rename.is_editing(index):
                enter_committed = self._rename.draw_input()
                imgui.table_next_column()
                ok_clicked = imgui.small_button("OK")
                imgui.table_next_column()
                cancel_clicked = imgui.small_button("Cancel")

                committed, new_name = self._rename.resolve(
                    committed=enter_committed or ok_clicked,
                    cancelled=cancel_clicked,
                )
                if committed:
                    self._apply_rename(doc, index, new_name)
            else:
                x, y, w, h = region.source_rect
                is_selected = doc.selected_region == index
                clicked, _ = imgui.selectable(
                    f"{region.texture_id}##sel",
                    is_selected,
                    int(
                        imgui.SelectableFlags_.span_all_columns
                        | imgui.SelectableFlags_.allow_overlap
                    ),
                )
                if is_selected and self._scroll_pending:
                    imgui.set_scroll_here_y(0.5)
                    self._scroll_pending = False
                if clicked:
                    self._select_region(index)
                if imgui.is_item_hovered():
                    dims = f"x={int(x)}  y={int(y)}  {int(w)} x {int(h)} px"
                    imgui.set_tooltip(f"{dims}\nDouble-click to rename")
                    start_rename = imgui.is_mouse_double_clicked(
                        imgui.MouseButton_.left
                    )

                imgui.table_next_column()
                start_rename = imgui.small_button("Rename") or start_rename
                imgui.table_next_column()
                if imgui.small_button("Delete"):
                    self._confirm.open(
                        "Delete Region",
                        f"Delete region '{region.texture_id}'?\n"
                        "Map tiles that use it will be marked as missing.",
                        "Delete",
                        partial(self._delete_region, doc, index),
                    )

        if start_rename:
            self._rename.start(index, region.texture_id)

    def _change_asset_id(self, doc: ImageDocument, new_id: str) -> None:
        if self._assets is None:
            self.ctx.ui.set_status("Asset service unavailable", StatusType.ERROR)
            return
        old_id = doc.asset_id
        try:
            if self._history is not None:
                self._history.execute(
                    SetAssetIdCommand(
                        doc=doc,
                        old_id=old_id,
                        new_id=new_id,
                        rename_fn=self._assets.request_change_id,
                    )
                )
            else:
                self._assets.request_change_id(old_id, new_id)
                doc.asset_id = new_id
                doc.mark_dirty()
        except Exception as exc:
            logger.exception("Failed to change asset id %r -> %r", old_id, new_id)
            self.ctx.ui.set_status(
                f"Failed to change Asset ID: {exc}", StatusType.ERROR
            )
            return

        self._id_text = new_id
        self._last_asset_id = new_id
        self.ctx.ui.set_status(f"Asset ID changed to '{new_id}'")

    def _convert_to_image(self, doc: ImageDocument) -> None:
        had_regions = bool(doc.regions)
        if not doc.is_spritesheet:
            return
        if self._history is not None:
            self._history.execute(SetAssetTypeCommand(doc, "spritesheet", "image"))
        elif not doc.set_asset_type("image"):
            return

        self._select_region(-1)
        self.status = "Converted to a standalone image." + (
            " Regions were kept as a backup." if had_regions else ""
        )

    def _apply_rename(self, doc: ImageDocument, index: int, new_name: str) -> None:
        old_name = doc.regions[index].texture_id
        cleaned = new_name.strip()
        if not cleaned or cleaned == old_name:
            return
        if any(
            i != index and r.texture_id == cleaned for i, r in enumerate(doc.regions)
        ):
            self.status = (
                f"Cannot rename to '{cleaned}': the name is invalid or already used."
            )
            return
        if self._history is not None:
            self._history.execute(RenameRegionCommand(doc, index, old_name, cleaned))
            self.status = f"Region renamed to '{cleaned}'."
        elif doc.rename_region(index, cleaned):
            self.status = f"Region renamed to '{cleaned}'."
        else:
            self.status = (
                f"Cannot rename to '{cleaned}': the name is invalid or already used."
            )

    def _delete_region(self, doc: ImageDocument, index: int) -> None:
        if not (0 <= index < len(doc.regions)):
            self.status = "Could not delete the region."
            return
        removed_name = doc.regions[index].texture_id
        if self._history is not None:
            self._history.execute(RemoveRegionCommand(doc, index))
            self._select_region(doc.selected_region)
        else:
            removed = doc.remove_region(index)
            if removed is None:
                self.status = "Could not delete the region."
                return
            selected = doc.selected_region
            if selected == index:
                self._select_region(-1)
            elif selected > index:
                self._select_region(selected - 1)

        self._rename.cancel()
        self.status = (
            f"Region '{removed_name}' deleted. "
            "Map tiles that used it are marked as missing."
        )
