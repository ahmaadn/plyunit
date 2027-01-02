"""Modal spritesheet grid slicer for picking animation frame ``source_rect`` values."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Final, Literal, Protocol

from imgui_bundle import imgui

from scripts.core.models.animation_document import (
    DEFAULT_FRAME_DURATION,
    MIN_FRAME_DURATION,
    Rect4i,
)
from scripts.core.models.asset_document import GridParams
from scripts.ui import widgets
from scripts.ui.framework import icons, imgui_ctx, text_utils, theme
from scripts.ui.modals.asset_picker import compute_texture_uvs

if TYPE_CHECKING:
    from scripts.services.assets import AssetService
    from scripts.services.project import ProjectService

__all__ = (
    "MAX_RENDERED_GRID_CELLS",
    "GridFramePickerModal",
    "apply_cols_rows",
    "cell_from_full_rect",
    "cell_to_full_rect",
    "compute_grid_fit_zoom",
    "extend_unique_cells",
    "grid_dimensions",
    "prune_invalid_cells",
    "resolve_asset_base_rect",
)

GridPickerMode = Literal["single", "multi"]
GridConfirmCallback = Callable[[str, list[Rect4i], GridParams, float | None], None]

MODAL_WIDTH: Final[float] = 940.0
MODAL_HEIGHT: Final[float] = 620.0
SIDEBAR_WIDTH: Final[float] = 292.0
PREVIEW_SIZE: Final[float] = 108.0
CHECKER_CELL_PX: Final[float] = 12.0
MIN_ZOOM: Final[float] = 0.5
MAX_ZOOM: Final[float] = 24.0
ZOOM_WHEEL_FACTOR: Final[float] = 1.2
MAX_RENDERED_GRID_CELLS: Final[int] = 4096
LABEL_COLUMN_EM: Final[float] = 5.8

_GRID_PAIR_FIELDS: Final[tuple[tuple[str, str, str, int], ...]] = (
    ("Cell size", "cell_width", "cell_height", 1),
    ("Offset", "offset_x", "offset_y", 0),
    ("Spacing", "spacing_x", "spacing_y", 0),
    ("Margin", "margin_x", "margin_y", 0),
)


class _RawTextureLike(Protocol):
    @property
    def id(self) -> int: ...
    @property
    def width(self) -> int: ...
    @property
    def height(self) -> int: ...


class _TextureLike(Protocol):
    @property
    def raw_texture(self) -> _RawTextureLike: ...
    @property
    def source_rect(self) -> tuple[float, float, float, float]: ...


def resolve_asset_base_rect(texture: _TextureLike) -> Rect4i:
    """Return clamped pixel bounds ``(x, y, w, h)`` sliced for ``texture``.

    Standalone images span the full texture; spritesheet regions slice inside
    their region ``source_rect`` while still emitting full-texture coordinates.
    """
    raw_w = max(1, texture.raw_texture.width)
    raw_h = max(1, texture.raw_texture.height)
    sx, sy, sw, sh = texture.source_rect
    bx = max(0, min(raw_w - 1, round(sx)))
    by = max(0, min(raw_h - 1, round(sy)))
    bw = max(1, min(raw_w - bx, round(abs(sw))))
    bh = max(1, min(raw_h - by, round(abs(sh))))
    return (bx, by, bw, bh)


def grid_dimensions(grid: GridParams) -> tuple[int, int]:
    """Return ``(cols, rows)`` of complete cells fitting inside the grid bounds."""
    avail_w = grid.width - 2 * grid.margin_x - grid.eff_offset_x
    avail_h = grid.height - 2 * grid.margin_y - grid.eff_offset_y
    if avail_w < grid.cell_width or avail_h < grid.cell_height:
        return (0, 0)
    cols = 1 + (avail_w - grid.cell_width) // grid.step_x
    rows = 1 + (avail_h - grid.cell_height) // grid.step_y
    return (max(0, cols), max(0, rows))


def cell_to_full_rect(
    grid: GridParams,
    col: int,
    row: int,
    base_rect: Rect4i,
) -> Rect4i:
    """Convert a grid ``(col, row)`` index into a full-texture integer ``Rect4i``."""
    bx, by, _bw, _bh = base_rect
    cx = bx + grid.margin_x + grid.eff_offset_x + col * grid.step_x
    cy = by + grid.margin_y + grid.eff_offset_y + row * grid.step_y
    return (cx, cy, grid.cell_width, grid.cell_height)


def cell_from_full_rect(
    grid: GridParams,
    rect: Rect4i,
    base_rect: Rect4i,
) -> tuple[int, int] | None:
    """Map an existing full-texture ``source_rect`` to ``(col, row)`` if aligned."""
    bx, by, _bw, _bh = base_rect
    rx, ry, rw, rh = rect
    if rw != grid.cell_width or rh != grid.cell_height:
        return None
    local_x = rx - bx - grid.margin_x - grid.eff_offset_x
    local_y = ry - by - grid.margin_y - grid.eff_offset_y
    if local_x < 0 or local_y < 0:
        return None
    if local_x % grid.step_x != 0 or local_y % grid.step_y != 0:
        return None
    col = local_x // grid.step_x
    row = local_y // grid.step_y
    cols, rows = grid_dimensions(grid)
    if 0 <= col < cols and 0 <= row < rows:
        return (col, row)
    return None


def apply_cols_rows(grid: GridParams, cols: int, rows: int) -> GridParams:
    """Compute ``cell_width``/``cell_height`` so ``(cols, rows)`` fill the grid area."""
    c = max(1, cols)
    r = max(1, rows)
    avail_w = max(1, grid.width - 2 * grid.margin_x - grid.eff_offset_x)
    avail_h = max(1, grid.height - 2 * grid.margin_y - grid.eff_offset_y)
    next_cw = max(1, (avail_w - (c - 1) * grid.spacing_x) // c)
    next_ch = max(1, (avail_h - (r - 1) * grid.spacing_y) // r)
    return grid.with_updates(cell_width=next_cw, cell_height=next_ch)


def prune_invalid_cells(
    selected: list[tuple[int, int]],
    grid: GridParams,
) -> list[tuple[int, int]]:
    """Keep click order while removing ``(col, row)`` entries outside valid bounds."""
    cols, rows = grid_dimensions(grid)
    return [(col, row) for col, row in selected if 0 <= col < cols and 0 <= row < rows]


def extend_unique_cells(
    selected: list[tuple[int, int]],
    to_add: list[tuple[int, int]],
) -> list[tuple[int, int]]:
    """Append cells from ``to_add`` not already in ``selected``, preserving order."""
    seen = set(selected)
    out = list(selected)
    for cell in to_add:
        if cell not in seen:
            seen.add(cell)
            out.append(cell)
    return out


def compute_grid_fit_zoom(
    base_w: int,
    base_h: int,
    canvas_w: float,
    canvas_h: float,
    *,
    padding: float = 24.0,
) -> float:
    """Compute zoom factor that fits ``base_w x base_h`` comfortably inside canvas."""
    usable_w = max(16.0, canvas_w - padding * 2.0)
    usable_h = max(16.0, canvas_h - padding * 2.0)
    fit = min(usable_w / max(1, base_w), usable_h / max(1, base_h))
    return max(MIN_ZOOM, min(MAX_ZOOM, fit))


def _draw_checkerboard(
    draw_list: imgui.ImDrawList,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    col_a: int,
    col_b: int,
    cell_px: float = CHECKER_CELL_PX,
) -> None:
    if x1 <= x0 or y1 <= y0:
        return
    step = max(4.0, cell_px)
    draw_list.add_rect_filled(imgui.ImVec2(x0, y0), imgui.ImVec2(x1, y1), col_a)
    row = 0
    y = y0
    while y < y1:
        y_end = min(y1, y + step)
        col = row % 2
        x = x0 + col * step
        while x < x1:
            x_end = min(x1, x + step)
            draw_list.add_rect_filled(
                imgui.ImVec2(x, y), imgui.ImVec2(x_end, y_end), col_b
            )
            x += step * 2.0
        y += step
        row += 1


def _with_alpha(color: imgui.ImVec4, alpha: float) -> int:
    return imgui.get_color_u32(imgui.ImVec4(color.x, color.y, color.z, alpha))


class GridFramePickerModal:
    """Interactive grid modal producing explicit full-texture ``source_rect``s."""

    def __init__(
        self,
        modal_id: str,
        *,
        assets: AssetService,
        project: ProjectService,
    ) -> None:
        self._modal_id = modal_id
        self._assets: AssetService = assets
        self._project: ProjectService = project

        self._mode: GridPickerMode = "multi"
        self._asset_id: str = ""
        self._grid: GridParams = GridParams()
        self._selected: list[tuple[int, int]] = []
        self._default_duration: float = DEFAULT_FRAME_DURATION
        self._override_duration: bool = False
        self._duration_value: float = DEFAULT_FRAME_DURATION

        self._zoom: float = 4.0
        self._pan_x: float = 0.0
        self._pan_y: float = 0.0
        self._needs_fit: bool = True
        self._show_checkerboard: bool = True

        self._preview_playing: bool = True
        self._preview_elapsed: float = 0.0
        self._preview_index: int = 0

        self._on_confirm: GridConfirmCallback | None = None
        self._on_change_asset: Callable[[str], None] | None = None
        self._should_open: bool = False

    def open(
        self,
        mode: GridPickerMode,
        *,
        asset_id: str,
        initial_grid: GridParams,
        default_duration: float = DEFAULT_FRAME_DURATION,
        initial_source_rect: Rect4i | None = None,
        on_confirm: GridConfirmCallback,
        on_change_asset: Callable[[str], None] | None = None,
    ) -> None:
        """Schedule the grid picker modal to open on the next frame."""
        self._mode = mode
        self._asset_id = asset_id
        self._default_duration = max(MIN_FRAME_DURATION, default_duration)
        self._override_duration = False
        self._duration_value = self._default_duration
        self._on_confirm = on_confirm
        self._on_change_asset = on_change_asset
        self._should_open = True
        self._needs_fit = True
        self._pan_x = 0.0
        self._pan_y = 0.0
        self._preview_playing = True
        self._preview_elapsed = 0.0
        self._preview_index = 0

        tex = self._assets.try_get_asset(asset_id)
        if tex is not None:
            base_rect = resolve_asset_base_rect(tex)
            self._grid = initial_grid.with_updates(
                width=base_rect[2], height=base_rect[3]
            )
            if mode == "single" and initial_source_rect is not None:
                matched = cell_from_full_rect(
                    self._grid, initial_source_rect, base_rect
                )
                self._selected = [matched] if matched is not None else []
            else:
                self._selected = []
        else:
            self._grid = initial_grid.with_updates(width=0, height=0)
            self._selected = []

    def _clear_callbacks(self) -> None:
        self._on_confirm = None
        self._on_change_asset = None

    def _theme_color(self, token: str) -> imgui.ImVec4:
        rgba = self._project.global_.ui.color_float(self._project.global_.theme, token)
        return imgui.ImVec4(*rgba)

    def _sync_grid_bounds(self, base_rect: Rect4i) -> None:
        if self._grid.width != base_rect[2] or self._grid.height != base_rect[3]:
            self._grid = self._grid.with_updates(
                width=base_rect[2], height=base_rect[3]
            )
        self._selected = prune_invalid_cells(self._selected, self._grid)
        if self._preview_index >= len(self._selected):
            self._preview_index = 0

    def draw(self) -> None:
        """Render the modal when active and invoke confirmation outside modal scope."""
        if self._on_confirm is None:
            return

        if self._should_open:
            imgui.open_popup(self._modal_id)
            self._should_open = False

        display = imgui.get_io().display_size
        max_w = max(480.0, display.x - 48.0) if display.x > 0.0 else MODAL_WIDTH
        max_h = max(360.0, display.y - 48.0) if display.y > 0.0 else MODAL_HEIGHT
        init_w = min(MODAL_WIDTH, max_w)
        init_h = min(MODAL_HEIGHT, max_h)

        center = imgui.get_main_viewport().get_center()
        imgui.set_next_window_pos(
            center, int(imgui.Cond_.appearing), imgui.ImVec2(0.5, 0.5)
        )
        imgui.set_next_window_size(
            imgui.ImVec2(init_w, init_h), int(imgui.Cond_.appearing)
        )

        modal_flags = int(
            imgui.WindowFlags_.no_scrollbar | imgui.WindowFlags_.no_scroll_with_mouse
        )
        invoke_confirm: (
            tuple[GridConfirmCallback, str, list[Rect4i], GridParams, float | None]
            | None
        ) = None
        invoke_change_asset: tuple[Callable[[str], None], str] | None = None
        double_click_confirm = False

        with imgui_ctx.popup_modal(self._modal_id, True, modal_flags) as (
            opened,
            visible,
        ):
            if not opened:
                return
            if not visible:
                self._clear_callbacks()
                imgui.close_current_popup()
                return

            tex = self._assets.try_get_asset(self._asset_id)
            base_rect: Rect4i | None = (
                resolve_asset_base_rect(tex) if tex is not None else None
            )
            if base_rect is not None:
                self._sync_grid_bounds(base_rect)

            change_clicked = self._draw_header(tex, base_rect)
            imgui.separator()

            footer_h = imgui.get_frame_height_with_spacing() + 12.0
            body_h = max(200.0, imgui.get_content_region_avail().y - footer_h)
            spacing_x = imgui.get_style().item_spacing.x
            avail_w = imgui.get_content_region_avail().x
            sidebar_w = min(SIDEBAR_WIDTH, max(220.0, avail_w * 0.36))
            canvas_w = max(200.0, avail_w - sidebar_w - spacing_x)

            with imgui_ctx.child(
                "##grid_picker_left",
                imgui.ImVec2(canvas_w, body_h),
                0,
                int(
                    imgui.WindowFlags_.no_scrollbar
                    | imgui.WindowFlags_.no_scroll_with_mouse
                ),
            ):
                double_click_confirm = self._draw_canvas_pane(tex, base_rect)

            imgui.same_line()
            with imgui_ctx.child(
                "##grid_picker_right",
                imgui.ImVec2(sidebar_w, body_h),
                int(imgui.ChildFlags_.borders),
            ):
                self._draw_sidebar(tex, base_rect)

            imgui.separator()
            confirmed, cancelled = self._draw_footer(base_rect, double_click_confirm)

            confirm_cb = self._on_confirm
            change_cb = self._on_change_asset
            if change_clicked and change_cb is not None:
                asset_id = self._asset_id
                self._clear_callbacks()
                imgui.close_current_popup()
                invoke_change_asset = (change_cb, asset_id)
            elif confirmed and base_rect is not None and self._selected:
                rects = [
                    cell_to_full_rect(self._grid, col, row, base_rect)
                    for col, row in self._selected
                ]
                saved_grid = self._grid.with_updates(width=0, height=0)
                dur_override = (
                    max(MIN_FRAME_DURATION, self._duration_value)
                    if (self._mode == "multi" and self._override_duration)
                    else None
                )
                asset_id = self._asset_id
                self._clear_callbacks()
                imgui.close_current_popup()
                invoke_confirm = (confirm_cb, asset_id, rects, saved_grid, dur_override)
            elif cancelled:
                self._clear_callbacks()
                imgui.close_current_popup()

        if invoke_change_asset is not None:
            cb, asset_id = invoke_change_asset
            cb(asset_id)
        elif invoke_confirm is not None:
            cb, asset_id, rects, saved_grid, dur_override = invoke_confirm
            cb(asset_id, rects, saved_grid, dur_override)

    def _draw_header(
        self,
        tex: _TextureLike | None,
        base_rect: Rect4i | None,
    ) -> bool:
        imgui.text_unformatted(self._asset_id or "(no asset)")
        if tex is not None and base_rect is not None:
            raw_w = tex.raw_texture.width
            raw_h = tex.raw_texture.height
            bx, by, bw, bh = base_rect
            imgui.same_line()
            with theme.muted_text():
                if bx == 0 and by == 0 and bw == raw_w and bh == raw_h:
                    imgui.text_unformatted(f"{bw}x{bh} px")
                else:
                    imgui.text_unformatted(
                        f"region [{bx}, {by}, {bw}, {bh}] in {raw_w}x{raw_h} px"
                    )
        else:
            imgui.same_line()
            with theme.error_text():
                imgui.text_unformatted("(texture not loaded)")

        if self._on_change_asset is None:
            return False

        label = "Change Asset..."
        btn_w = widgets.button_width(label)
        if imgui.get_content_region_avail().x > btn_w + 12.0:
            widgets.align_right(btn_w, same_line=True)
        return widgets.button(label, tooltip="Pick a different texture asset or region")

    def _draw_canvas_pane(
        self,
        tex: _TextureLike | None,
        base_rect: Rect4i | None,
    ) -> bool:
        if widgets.button("Fit", tooltip="Fit texture in preview area"):
            self._needs_fit = True
            self._pan_x = 0.0
            self._pan_y = 0.0
        imgui.same_line()
        if widgets.button("1:1", tooltip="Reset zoom to 100%"):
            self._zoom = 1.0
            self._pan_x = 0.0
            self._pan_y = 0.0
            self._needs_fit = False
        imgui.same_line()
        if widgets.button("-##grid_zoom_out", tooltip="Zoom out"):
            self._zoom = max(MIN_ZOOM, self._zoom / ZOOM_WHEEL_FACTOR)
            self._needs_fit = False
        imgui.same_line()
        imgui.text_unformatted(f"{round(self._zoom * 100.0)}%")
        imgui.same_line()
        if widgets.button("+##grid_zoom_in", tooltip="Zoom in"):
            self._zoom = min(MAX_ZOOM, self._zoom * ZOOM_WHEEL_FACTOR)
            self._needs_fit = False
        imgui.same_line()
        if widgets.toggle_icon_button(
            self._show_checkerboard,
            icon_active=icons.CHECKERBOARD,
            icon_inactive=icons.CHECKERBOARD,
            id_suffix="grid_picker_checker",
            tooltip_active="Checkerboard: ON",
            tooltip_inactive="Checkerboard: OFF",
        ):
            self._show_checkerboard = not self._show_checkerboard
        imgui.same_line()
        with theme.muted_text():
            imgui.text_unformatted(icons.INFO)
        text_utils.set_tooltip(
            "Scroll: zoom\n"
            "Middle mouse or Space + drag: pan\n"
            "Click cell: toggle selection"
            + (
                "\nDouble-click cell: apply immediately"
                if self._mode == "single"
                else ""
            )
        )

        canvas_size = imgui.get_content_region_avail()
        canvas_w = max(64.0, canvas_size.x)
        canvas_h = max(64.0, canvas_size.y)

        if tex is None or base_rect is None:
            with widgets.bordered_child("##grid_canvas_empty", height=canvas_h):
                widgets.vspace(16.0)
                with theme.error_text():
                    imgui.text_wrapped(
                        f"Asset texture '{self._asset_id}' is not loaded."
                    )
            return False

        _bx, _by, bw, bh = base_rect
        if self._needs_fit:
            self._zoom = compute_grid_fit_zoom(bw, bh, canvas_w, canvas_h)
            self._pan_x = 0.0
            self._pan_y = 0.0
            self._needs_fit = False

        double_click_confirm = False
        with (
            theme.style_color(child_bg=self._theme_color("timeline_bg")),
            imgui_ctx.child(
                "##grid_canvas",
                imgui.ImVec2(canvas_w, canvas_h),
                int(imgui.ChildFlags_.borders),
                int(
                    imgui.WindowFlags_.no_scrollbar
                    | imgui.WindowFlags_.no_scroll_with_mouse
                ),
            ),
        ):
            origin = imgui.get_cursor_screen_pos()
            view_w = max(1.0, imgui.get_content_region_avail().x)
            view_h = max(1.0, imgui.get_content_region_avail().y)
            imgui.invisible_button("##grid_canvas_hit", imgui.ImVec2(view_w, view_h))
            hovered = imgui.is_item_hovered()
            active = imgui.is_item_active()

            io = imgui.get_io()
            mx = io.mouse_pos.x
            my = io.mouse_pos.y
            cx = origin.x + view_w * 0.5
            cy = origin.y + view_h * 0.5

            if hovered and io.mouse_wheel != 0.0:
                old_zoom = self._zoom
                img_x0_old = cx - bw * old_zoom * 0.5 + self._pan_x
                img_y0_old = cy - bh * old_zoom * 0.5 + self._pan_y
                local_x = (mx - img_x0_old) / old_zoom
                local_y = (my - img_y0_old) / old_zoom
                factor = (
                    ZOOM_WHEEL_FACTOR
                    if io.mouse_wheel > 0.0
                    else (1.0 / ZOOM_WHEEL_FACTOR)
                )
                new_zoom = max(MIN_ZOOM, min(MAX_ZOOM, old_zoom * factor))
                self._zoom = new_zoom
                self._pan_x = mx - cx + bw * new_zoom * 0.5 - local_x * new_zoom
                self._pan_y = my - cy + bh * new_zoom * 0.5 - local_y * new_zoom

            space_pan = (
                imgui.is_key_down(imgui.Key.space)
                and (active or hovered)
                and imgui.is_mouse_dragging(imgui.MouseButton_.left, 0.0)
            )
            middle_pan = (active or hovered) and imgui.is_mouse_dragging(
                imgui.MouseButton_.middle, 0.0
            )
            if space_pan or middle_pan:
                self._pan_x += io.mouse_delta.x
                self._pan_y += io.mouse_delta.y

            img_w = bw * self._zoom
            img_h = bh * self._zoom
            img_x0 = cx - img_w * 0.5 + self._pan_x
            img_y0 = cy - img_h * 0.5 + self._pan_y
            img_x1 = img_x0 + img_w
            img_y1 = img_y0 + img_h

            draw_list = imgui.get_window_draw_list()
            clip_p0 = origin
            clip_p1 = imgui.ImVec2(origin.x + view_w, origin.y + view_h)
            draw_list.push_clip_rect(clip_p0, clip_p1, True)
            try:
                if self._show_checkerboard:
                    col_a = imgui.get_color_u32(self._theme_color("canvas_checker_a"))
                    col_b = imgui.get_color_u32(self._theme_color("canvas_checker_b"))
                    _draw_checkerboard(
                        draw_list, img_x0, img_y0, img_x1, img_y1, col_a, col_b
                    )

                uv0, uv1, _sw, _sh = compute_texture_uvs(tex, base_rect)
                draw_list.add_image(
                    imgui.ImTextureRef(tex.raw_texture.id),
                    imgui.ImVec2(img_x0, img_y0),
                    imgui.ImVec2(img_x1, img_y1),
                    uv0,
                    uv1,
                )

                outline_col = imgui.get_color_u32(self._theme_color("canvas_grid"))
                draw_list.add_rect(
                    imgui.ImVec2(img_x0, img_y0),
                    imgui.ImVec2(img_x1, img_y1),
                    outline_col,
                    rounding=0.0,
                    flags=0,
                    thickness=1.0,
                )

                cols, rows = grid_dimensions(self._grid)
                total_cells = cols * rows
                hovered_cell: tuple[int, int] | None = None
                if (
                    hovered
                    and total_cells > 0
                    and total_cells <= MAX_RENDERED_GRID_CELLS
                ):
                    lx = (mx - img_x0) / self._zoom
                    ly = (my - img_y0) / self._zoom
                    hovered_cell = self._grid.cell_at(lx, ly)

                if total_cells > 0 and total_cells <= MAX_RENDERED_GRID_CELLS:
                    sel_color = self._theme_color("canvas_selection")
                    sel_fill = _with_alpha(sel_color, 0.28)
                    sel_border = imgui.get_color_u32(sel_color)
                    hover_fill = _with_alpha(sel_color, 0.14)
                    badge_bg = imgui.get_color_u32(imgui.Col_.button_active)
                    badge_fg = imgui.get_color_u32(imgui.Col_.text)
                    selected_order = {
                        cell: idx + 1 for idx, cell in enumerate(self._selected)
                    }

                    for row in range(rows):
                        for col in range(cols):
                            rx, ry, rw, rh = self._grid.cell_rect(col, row)
                            px0 = img_x0 + rx * self._zoom
                            py0 = img_y0 + ry * self._zoom
                            px1 = px0 + rw * self._zoom
                            py1 = py0 + rh * self._zoom
                            cell = (col, row)
                            order = selected_order.get(cell)

                            if order is not None:
                                draw_list.add_rect_filled(
                                    imgui.ImVec2(px0, py0),
                                    imgui.ImVec2(px1, py1),
                                    sel_fill,
                                )
                                draw_list.add_rect(
                                    imgui.ImVec2(px0, py0),
                                    imgui.ImVec2(px1, py1),
                                    sel_border,
                                    rounding=0.0,
                                    flags=0,
                                    thickness=2.0,
                                )
                            else:
                                if cell == hovered_cell:
                                    draw_list.add_rect_filled(
                                        imgui.ImVec2(px0, py0),
                                        imgui.ImVec2(px1, py1),
                                        hover_fill,
                                    )
                                draw_list.add_rect(
                                    imgui.ImVec2(px0, py0),
                                    imgui.ImVec2(px1, py1),
                                    sel_border if cell == hovered_cell else outline_col,
                                    rounding=0.0,
                                    flags=0,
                                    thickness=1.5 if cell == hovered_cell else 1.0,
                                )

                            if (
                                order is not None
                                and self._mode == "multi"
                                and (px1 - px0) >= 18.0
                                and (py1 - py0) >= 16.0
                            ):
                                badge = f"#{order}"
                                tsz = imgui.calc_text_size(badge)
                                pad_x = 3.0
                                pad_y = 1.0
                                bx1 = min(px1, px0 + tsz.x + pad_x * 2.0)
                                by1 = min(py1, py0 + tsz.y + pad_y * 2.0)
                                draw_list.add_rect_filled(
                                    imgui.ImVec2(px0 + 1.0, py0 + 1.0),
                                    imgui.ImVec2(bx1 + 1.0, by1 + 1.0),
                                    badge_bg,
                                    2.0,
                                )
                                draw_list.add_text(
                                    imgui.ImVec2(px0 + pad_x + 1.0, py0 + pad_y + 1.0),
                                    badge_fg,
                                    badge,
                                )
            finally:
                draw_list.pop_clip_rect()

            if hovered_cell is not None:
                hc, hr = hovered_cell
                full_r = cell_to_full_rect(self._grid, hc, hr, base_rect)
                text_utils.set_tooltip(
                    f"Cell ({hc}, {hr})\nsource_rect: [{full_r[0]}, {full_r[1]}, "
                    f"{full_r[2]}, {full_r[3]}]"
                )
                if imgui.is_mouse_clicked(
                    imgui.MouseButton_.left
                ) and not imgui.is_key_down(imgui.Key.space):
                    self._toggle_cell(hovered_cell)
                if self._mode == "single" and imgui.is_mouse_double_clicked(
                    imgui.MouseButton_.left
                ):
                    self._selected = [hovered_cell]
                    double_click_confirm = True

        return double_click_confirm

    def _toggle_cell(self, cell: tuple[int, int]) -> None:
        if self._mode == "single":
            self._selected = [cell]
            return
        if cell in self._selected:
            self._selected.remove(cell)
        else:
            self._selected.append(cell)
        if self._preview_index >= len(self._selected):
            self._preview_index = 0

    def _draw_sidebar(
        self,
        tex: _TextureLike | None,
        base_rect: Rect4i | None,
    ) -> None:
        self._draw_grid_settings(base_rect)
        if self._mode == "multi":
            imgui.separator()
            self._draw_quick_select()
            imgui.separator()
            self._draw_duration_section()
        imgui.separator()
        self._draw_preview_section(tex, base_rect)

    def _draw_grid_settings(self, base_rect: Rect4i | None) -> None:
        imgui.text_unformatted("Grid Settings")
        cols, rows = grid_dimensions(self._grid)
        grid = self._grid
        changed_any = False

        next_cw = grid.cell_width
        next_ch = grid.cell_height
        next_ox = grid.offset_x
        next_oy = grid.offset_y
        next_sx = grid.spacing_x
        next_sy = grid.spacing_y
        next_mx = grid.margin_x
        next_my = grid.margin_y
        next_snap = grid.snap

        with widgets.form_table(
            "##grid_picker_form", label_em=LABEL_COLUMN_EM
        ) as opened:
            if opened:
                with widgets.form_row("Cols x Rows"):
                    cr_changed, cr_vals = imgui.input_int2(
                        "##grid_cols_rows", [max(1, cols), max(1, rows)]
                    )
                    if cr_changed and base_rect is not None:
                        updated = apply_cols_rows(grid, cr_vals[0], cr_vals[1])
                        next_cw = updated.cell_width
                        next_ch = updated.cell_height
                        changed_any = True
                    text_utils.set_tooltip(
                        "Automatically computes Cell size to fit this column/row count"
                    )

                for label, name_x, name_y, minimum in _GRID_PAIR_FIELDS:
                    with widgets.form_row(label):
                        changed, values = imgui.input_int2(
                            f"##gp_{name_x}",
                            [getattr(grid, name_x), getattr(grid, name_y)],
                        )
                        if changed:
                            vx = max(minimum, values[0])
                            vy = max(minimum, values[1])
                            if name_x == "cell_width":
                                next_cw, next_ch = vx, vy
                            elif name_x == "offset_x":
                                next_ox, next_oy = vx, vy
                            elif name_x == "spacing_x":
                                next_sx, next_sy = vx, vy
                            elif name_x == "margin_x":
                                next_mx, next_my = vx, vy
                            changed_any = True

                with widgets.form_row("Snap", stretch_width=False):
                    snap_changed, snap_val = imgui.checkbox(
                        "Snap to grid##gp_snap", grid.snap
                    )
                    if snap_changed:
                        next_snap = snap_val
                        changed_any = True

        if changed_any:
            self._grid = grid.with_updates(
                cell_width=next_cw,
                cell_height=next_ch,
                offset_x=next_ox,
                offset_y=next_oy,
                spacing_x=next_sx,
                spacing_y=next_sy,
                margin_x=next_mx,
                margin_y=next_my,
                snap=next_snap,
            )
            self._selected = prune_invalid_cells(self._selected, self._grid)
            if self._preview_index >= len(self._selected):
                self._preview_index = 0
            cols, rows = grid_dimensions(self._grid)

        total = cols * rows
        if base_rect is not None and total == 0:
            with theme.error_text():
                imgui.text_wrapped(
                    f"No complete cells fit in {base_rect[2]}x{base_rect[3]} "
                    "with current grid settings. Adjust Cell size or Cols x Rows."
                )
        elif total > MAX_RENDERED_GRID_CELLS:
            with theme.error_text():
                imgui.text_wrapped(
                    f"{total} cells exceeds interactive limit "
                    f"({MAX_RENDERED_GRID_CELLS}). Increase Cell size."
                )
        else:
            with theme.muted_text():
                imgui.text_unformatted(f"Grid: {cols}x{rows} ({total} cells)")

    def _draw_quick_select(self) -> None:
        imgui.text_unformatted("Quick Select")
        cols, rows = grid_dimensions(self._grid)
        total = cols * rows
        has_cells = 0 < total <= MAX_RENDERED_GRID_CELLS
        anchor_col, anchor_row = self._selected[-1] if self._selected else (0, 0)

        with theme.disabled(not has_cells):
            if widgets.button(
                "Select Row", tooltip=f"Add all cells in row {anchor_row}"
            ):
                row_cells = [(c, anchor_row) for c in range(cols)]
                self._selected = extend_unique_cells(self._selected, row_cells)
            imgui.same_line()
            if widgets.button(
                "Select Col", tooltip=f"Add all cells in col {anchor_col}"
            ):
                col_cells = [(anchor_col, r) for r in range(rows)]
                self._selected = extend_unique_cells(self._selected, col_cells)
            if widgets.button("Select All", tooltip="Add every complete grid cell"):
                all_cells = [(c, r) for r in range(rows) for c in range(cols)]
                self._selected = extend_unique_cells(self._selected, all_cells)
            imgui.same_line()
        with theme.disabled(not self._selected):
            if widgets.button("Clear", tooltip="Clear selected cells"):
                self._selected.clear()
                self._preview_index = 0

    def _draw_duration_section(self) -> None:
        imgui.text_unformatted("Frame Duration")
        changed, val = imgui.checkbox(
            "Override duration##gp_ovr_dur", self._override_duration
        )
        if changed:
            self._override_duration = val
        with theme.disabled(not self._override_duration):
            d_changed, d_val = imgui.input_float(
                "Duration (s)##gp_dur",
                self._duration_value,
                0.01,
                0.1,
                "%.3f",
            )
            if d_changed:
                self._duration_value = max(MIN_FRAME_DURATION, float(d_val))
        if not self._override_duration:
            with theme.muted_text():
                imgui.text_unformatted(
                    f"Inherits clip default ({self._default_duration:.3f}s)"
                )

    def _draw_preview_section(
        self,
        tex: _TextureLike | None,
        base_rect: Rect4i | None,
    ) -> None:
        imgui.text_unformatted("Preview")
        if self._mode == "multi":
            imgui.same_line()
            if widgets.toggle_icon_button(
                self._preview_playing,
                icon_active=icons.PAUSE,
                icon_inactive=icons.PLAY,
                id_suffix="gp_preview_play",
                tooltip_active="Pause preview",
                tooltip_inactive="Play preview",
            ):
                self._preview_playing = not self._preview_playing
            if self._selected:
                imgui.same_line()
                with theme.muted_text():
                    imgui.text_unformatted(
                        f"{self._preview_index + 1}/{len(self._selected)}"
                    )

        step_dur = max(
            MIN_FRAME_DURATION,
            self._duration_value if self._override_duration else self._default_duration,
        )
        if self._mode == "multi" and self._preview_playing and len(self._selected) > 1:
            dt = max(0.0, min(0.25, imgui.get_io().delta_time))
            self._preview_elapsed += dt
            while self._preview_elapsed >= step_dur:
                self._preview_elapsed -= step_dur
                self._preview_index = (self._preview_index + 1) % len(self._selected)
        elif not self._selected:
            self._preview_index = 0
            self._preview_elapsed = 0.0

        pos = imgui.get_cursor_screen_pos()
        box_size = PREVIEW_SIZE
        imgui.dummy(imgui.ImVec2(box_size, box_size))
        draw_list = imgui.get_window_draw_list()
        col_a = imgui.get_color_u32(self._theme_color("canvas_checker_a"))
        col_b = imgui.get_color_u32(self._theme_color("canvas_checker_b"))
        _draw_checkerboard(
            draw_list,
            pos.x,
            pos.y,
            pos.x + box_size,
            pos.y + box_size,
            col_a,
            col_b,
            cell_px=10.0,
        )
        border_col = imgui.get_color_u32(imgui.Col_.border)
        draw_list.add_rect(
            pos,
            imgui.ImVec2(pos.x + box_size, pos.y + box_size),
            border_col,
            rounding=2.0,
            flags=0,
            thickness=1.0,
        )

        if tex is not None and base_rect is not None and self._selected:
            idx = self._preview_index % len(self._selected)
            col, row = self._selected[idx]
            full_rect = cell_to_full_rect(self._grid, col, row, base_rect)
            uv0, uv1, sw, sh = compute_texture_uvs(tex, full_rect)
            scale = min((box_size - 8.0) / sw, (box_size - 8.0) / sh)
            dw = max(1.0, sw * scale)
            dh = max(1.0, sh * scale)
            dx = pos.x + (box_size - dw) * 0.5
            dy = pos.y + (box_size - dh) * 0.5
            draw_list.add_image(
                imgui.ImTextureRef(tex.raw_texture.id),
                imgui.ImVec2(dx, dy),
                imgui.ImVec2(dx + dw, dy + dh),
                uv0,
                uv1,
            )
            with theme.muted_text():
                imgui.text_unformatted(
                    f"[{full_rect[0]}, {full_rect[1]}, {full_rect[2]}, {full_rect[3]}]"
                )
        else:
            with theme.muted_text():
                imgui.text_unformatted("Select a cell to preview")

    def _draw_footer(
        self,
        base_rect: Rect4i | None,
        double_click_confirm: bool,
    ) -> tuple[bool, bool]:
        count = len(self._selected)
        if self._mode == "single":
            if count == 1 and base_rect is not None:
                rect = cell_to_full_rect(
                    self._grid, self._selected[0][0], self._selected[0][1], base_rect
                )
                summary = f"Rect: [{rect[0]}, {rect[1]}, {rect[2]}, {rect[3]}]"
            else:
                summary = "Click a grid cell to select source_rect"
        else:
            summary = f"{count} cell(s) selected · explicit source_rect per frame"

        with theme.muted_text():
            imgui.text_unformatted(summary)

        confirm_label = (
            f"Add {count} Frame" + ("" if count == 1 else "s")
            if self._mode == "multi"
            else "Apply Rect"
        )
        cancel_label = "Cancel"
        confirm_w = max(124.0, widgets.button_width(confirm_label))
        cancel_w = widgets.button_width(cancel_label)
        spacing_x = imgui.get_style().item_spacing.x
        widgets.align_right(confirm_w + cancel_w + spacing_x, same_line=True)

        can_confirm = count > 0 and base_rect is not None
        with (
            theme.disabled(not can_confirm),
            theme.primary_button() if can_confirm else theme.id_scope("gp_ok"),
        ):
            confirmed = imgui.button(confirm_label, imgui.ImVec2(confirm_w, 0.0))
        imgui.same_line()
        cancelled = imgui.button(cancel_label, imgui.ImVec2(cancel_w, 0.0)) or (
            imgui.is_key_pressed(imgui.Key.escape) and not imgui.is_any_item_active()
        )
        if double_click_confirm and can_confirm:
            confirmed = True
        return confirmed, cancelled
