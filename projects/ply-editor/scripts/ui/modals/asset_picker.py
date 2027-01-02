"""Modal dialog for picking single or multiple texture assets."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Final, Literal

from imgui_bundle import imgui

from scripts.ui import widgets
from scripts.ui.framework import icons, imgui_ctx, text_utils, theme

if TYPE_CHECKING:
    from scripts.services.assets import AssetService

__all__ = ("AssetPickerModal", "compute_texture_uvs")

TILE_WIDTH: Final[float] = 104.0
TILE_HEIGHT: Final[float] = 102.0
THUMB_SIZE: Final[float] = 56.0
MODAL_WIDTH: Final[float] = 680.0
MODAL_HEIGHT: Final[float] = 480.0


def compute_texture_uvs(
    texture: object,
    source_rect_override: tuple[int, int, int, int] | None = None,
) -> tuple[imgui.ImVec2, imgui.ImVec2, float, float]:
    """Compute ImGui ``(uv0, uv1, src_w, src_h)`` for a texture handle."""
    raw = texture.raw_texture  # type: ignore[attr-defined]
    tex_w = float(max(1, raw.width))
    tex_h = float(max(1, raw.height))
    rect = (
        source_rect_override
        if source_rect_override is not None
        else texture.source_rect  # type: ignore[attr-defined]
    )
    sx, sy, sw, sh = (float(rect[0]), float(rect[1]), float(rect[2]), float(rect[3]))
    uv0 = imgui.ImVec2(sx / tex_w, sy / tex_h)
    uv1 = imgui.ImVec2((sx + sw) / tex_w, (sy + sh) / tex_h)
    return uv0, uv1, max(1.0, abs(sw)), max(1.0, abs(sh))


def _fit_thumb_size(src_w: float, src_h: float, max_size: float) -> tuple[float, float]:
    scale = min(max_size / max(1.0, src_w), max_size / max(1.0, src_h))
    return max(1.0, src_w * scale), max(1.0, src_h * scale)


class AssetPickerModal:
    """Modal asset browser supporting single-select and multi-select (batch add)."""

    def __init__(
        self,
        modal_id: str = "Asset Picker",
        *,
        assets: AssetService,
    ) -> None:
        self._modal_id = modal_id
        self._assets: AssetService = assets
        self._mode: Literal["single", "multi"] = "multi"
        self._on_confirm: Callable[[list[str]], None] | None = None
        self._on_grid_request: Callable[[str], None] | None = None
        self._should_open: bool = False
        self._search: str = ""
        self._sheet_filter: str = "All"
        self._selected: list[str] = []

    def open(
        self,
        mode: Literal["single", "multi"],
        on_confirm: Callable[[list[str]], None],
        *,
        initial_asset_id: str | None = None,
        on_grid_request: Callable[[str], None] | None = None,
    ) -> None:
        self._mode = mode
        self._on_confirm = on_confirm
        self._on_grid_request = on_grid_request
        self._should_open = True
        self._search = ""
        self._sheet_filter = "All"
        self._selected = [initial_asset_id] if initial_asset_id else []

    def draw(self) -> None:
        if self._on_confirm is None:
            return

        if self._should_open:
            imgui.open_popup(self._modal_id)
            self._should_open = False

        center = imgui.get_main_viewport().get_center()
        imgui.set_next_window_pos(
            center, int(imgui.Cond_.appearing), imgui.ImVec2(0.5, 0.5)
        )
        imgui.set_next_window_size(
            imgui.ImVec2(MODAL_WIDTH, MODAL_HEIGHT), int(imgui.Cond_.appearing)
        )

        invoke_callback: tuple[Callable[[list[str]], None], list[str]] | None = None
        invoke_grid: tuple[Callable[[str], None], str] | None = None
        with imgui_ctx.popup_modal(self._modal_id, True) as (opened, visible):
            if not opened:
                return
            if not visible:
                self._on_confirm = None
                self._on_grid_request = None
                imgui.close_current_popup()
                return

            assets = self._assets
            all_ids = assets.list_texture_ids() if assets is not None else []

            sheet_names: set[str] = set()
            if assets is not None:
                for aid in all_ids:
                    sheet = assets.get_texture_sheet_id(aid)
                    if sheet:
                        sheet_names.add(sheet)
            filter_options = ["All", "Standalone", *sorted(sheet_names)]
            if self._sheet_filter not in filter_options:
                self._sheet_filter = "All"

            avail_w = imgui.get_content_region_avail().x
            filter_w = min(190.0, avail_w * 0.35)
            search_w = max(80.0, avail_w - filter_w - imgui.get_style().item_spacing.x)
            changed, next_search = widgets.search_input(
                "##asset_picker_search",
                self._search,
                hint="Search asset ID...",
                width=search_w,
            )
            if changed:
                self._search = next_search

            imgui.same_line()
            imgui.set_next_item_width(filter_w)
            filter_idx = filter_options.index(self._sheet_filter)
            combo_changed, next_idx = imgui.combo(
                "##asset_picker_sheet", filter_idx, filter_options
            )
            if combo_changed and 0 <= next_idx < len(filter_options):
                self._sheet_filter = filter_options[next_idx]

            query = self._search.strip().lower()
            filtered: list[str] = []
            for aid in all_ids:
                if query and query not in aid.lower():
                    continue
                sheet = assets.get_texture_sheet_id(aid) if assets is not None else None
                if self._sheet_filter == "Standalone" and sheet is not None:
                    continue
                if (
                    self._sheet_filter not in ("All", "Standalone")
                    and sheet != self._sheet_filter
                ):
                    continue
                filtered.append(aid)

            imgui.separator()

            footer_h = imgui.get_frame_height_with_spacing() + 10.0
            grid_h = max(120.0, imgui.get_content_region_avail().y - footer_h)
            double_clicked_confirm = False

            with widgets.bordered_child("##asset_picker_grid", height=grid_h):
                if not filtered:
                    widgets.vspace(12.0)
                    widgets.disabled_text("No matching texture assets found.")
                elif assets is not None:
                    cols = max(
                        1,
                        int(
                            (
                                imgui.get_content_region_avail().x
                                + imgui.get_style().item_spacing.x
                            )
                            // (TILE_WIDTH + imgui.get_style().item_spacing.x)
                        ),
                    )
                    for idx, aid in enumerate(filtered):
                        if idx % cols != 0:
                            imgui.same_line()
                        if self._draw_tile(assets, aid):
                            double_clicked_confirm = True

            imgui.separator()

            if self._mode == "multi":
                if widgets.button("Select Visible", tooltip="Add all filtered items"):
                    for aid in filtered:
                        if aid not in self._selected:
                            self._selected.append(aid)
                imgui.same_line()
                if widgets.button("Clear", tooltip="Clear selection"):
                    self._selected.clear()
                imgui.same_line()

            spacing_x = imgui.get_style().item_spacing.x
            show_grid_btn = self._mode == "multi" and self._on_grid_request is not None
            grid_label = f"{icons.GRID} Grid Frames..."
            grid_w = max(120.0, widgets.button_width(grid_label))
            confirm_label = (
                f"Add Selected ({len(self._selected)})"
                if self._mode == "multi"
                else "Select"
            )
            cancel_label = "Cancel"
            btn_w = max(120.0, widgets.button_width(confirm_label))
            cancel_w = widgets.button_width(cancel_label)
            right_total = btn_w + cancel_w + spacing_x
            if show_grid_btn:
                right_total += grid_w + spacing_x
            widgets.align_right(right_total, same_line=self._mode == "multi")

            grid_clicked = False
            can_grid = show_grid_btn and len(self._selected) == 1
            if show_grid_btn:
                with theme.disabled(not can_grid):
                    grid_clicked = imgui.button(grid_label, imgui.ImVec2(grid_w, 0.0))
                text_utils.set_tooltip(
                    "Slice the selected asset or region into grid frames "
                    "(select exactly 1 item)"
                )
                imgui.same_line()

            can_confirm = bool(self._selected)
            with theme.disabled(not can_confirm):
                confirmed = imgui.button(confirm_label, imgui.ImVec2(btn_w, 0.0))
            imgui.same_line()
            cancelled = imgui.button(cancel_label, imgui.ImVec2(cancel_w, 0.0)) or (
                imgui.is_key_pressed(imgui.Key.escape)
                and not imgui.is_any_item_active()
            )

            if double_clicked_confirm and can_confirm:
                confirmed = True

            callback = self._on_confirm
            grid_callback = self._on_grid_request
            chosen = list(self._selected)
            if grid_clicked and can_grid and grid_callback is not None:
                self._on_confirm = None
                self._on_grid_request = None
                imgui.close_current_popup()
                invoke_grid = (grid_callback, chosen[0])
            elif confirmed and can_confirm:
                self._on_confirm = None
                self._on_grid_request = None
                imgui.close_current_popup()
                invoke_callback = (callback, chosen)
            elif cancelled:
                self._on_confirm = None
                self._on_grid_request = None
                imgui.close_current_popup()

        if invoke_grid is not None:
            grid_cb, selected_id = invoke_grid
            grid_cb(selected_id)
        elif invoke_callback is not None:
            cb, selected = invoke_callback
            cb(selected)

    def _draw_tile(self, assets: AssetService, asset_id: str) -> bool:
        is_selected = asset_id in self._selected
        sel_order = self._selected.index(asset_id) + 1 if is_selected else 0

        double_clicked = False
        with theme.id_scope(asset_id):
            pos = imgui.get_cursor_screen_pos()
            clicked, _ = imgui.selectable(
                "##tile",
                is_selected,
                int(imgui.SelectableFlags_.allow_double_click),
                imgui.ImVec2(TILE_WIDTH, TILE_HEIGHT),
            )
            if clicked:
                if self._mode == "single":
                    self._selected = [asset_id]
                    if imgui.is_mouse_double_clicked(0):
                        double_clicked = True
                elif is_selected:
                    self._selected.remove(asset_id)
                else:
                    self._selected.append(asset_id)

            text_utils.set_tooltip(asset_id)

            draw_list = imgui.get_window_draw_list()
            tex = assets.try_get_asset(asset_id)
            if tex is not None:
                uv0, uv1, sw, sh = compute_texture_uvs(tex)
                tw, th = _fit_thumb_size(sw, sh, THUMB_SIZE)
                img_x = pos.x + (TILE_WIDTH - tw) * 0.5
                img_y = pos.y + 8.0 + (THUMB_SIZE - th) * 0.5
                draw_list.add_image(
                    imgui.ImTextureRef(tex.raw_texture.id),
                    imgui.ImVec2(img_x, img_y),
                    imgui.ImVec2(img_x + tw, img_y + th),
                    uv0,
                    uv1,
                )
            else:
                miss_col = imgui.get_color_u32(imgui.ImVec4(0.95, 0.3, 0.4, 0.85))
                bx0 = pos.x + (TILE_WIDTH - THUMB_SIZE) * 0.5
                by0 = pos.y + 8.0
                draw_list.add_rect(
                    imgui.ImVec2(bx0, by0),
                    imgui.ImVec2(bx0 + THUMB_SIZE, by0 + THUMB_SIZE),
                    miss_col,
                    rounding=4.0,
                    flags=0,
                    thickness=1.0,
                )
                text_sz = imgui.calc_text_size("?")
                draw_list.add_text(
                    imgui.ImVec2(
                        bx0 + (THUMB_SIZE - text_sz.x) * 0.5,
                        by0 + (THUMB_SIZE - text_sz.y) * 0.5,
                    ),
                    miss_col,
                    "?",
                )

            if is_selected and self._mode == "multi":
                badge = f"#{sel_order}"
                badge_col = imgui.get_color_u32(imgui.Col_.button_active)
                text_col = imgui.get_color_u32(imgui.Col_.text)
                draw_list.add_rect_filled(
                    imgui.ImVec2(pos.x + 4.0, pos.y + 4.0),
                    imgui.ImVec2(pos.x + 30.0, pos.y + 22.0),
                    badge_col,
                    3.0,
                )
                draw_list.add_text(
                    imgui.ImVec2(pos.x + 7.0, pos.y + 5.0), text_col, badge
                )

            label = asset_id
            max_text_w = TILE_WIDTH - 10.0
            if imgui.calc_text_size(label).x > max_text_w:
                while (
                    len(label) > 1
                    and imgui.calc_text_size(f"{label}...").x > max_text_w
                ):
                    label = label[:-1]
                label = f"{label}..."
            text_w = imgui.calc_text_size(label).x
            text_x = pos.x + max(4.0, (TILE_WIDTH - text_w) * 0.5)
            text_y = pos.y + 8.0 + THUMB_SIZE + 6.0
            draw_list.add_text(
                imgui.ImVec2(text_x, text_y),
                imgui.get_color_u32(imgui.Col_.text),
                label,
            )

        return double_clicked
