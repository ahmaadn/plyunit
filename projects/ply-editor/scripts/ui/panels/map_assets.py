"""Bottom-drawer texture asset browser panel for tilemap editing."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Final, Literal

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.commands.map_commands import (
    AddTilesetEntriesCommand,
    RemoveTilesetEntryCommand,
    SetTilePhysicsCommand,
)
from scripts.core.models.map_document import MapDocument, TilesetEntryModel
from scripts.services.map_io_service import tile_is_oversized
from scripts.ui import widgets
from scripts.ui.framework import theme
from scripts.ui.framework.registry import register_panel
from scripts.ui.modals.asset_picker import compute_texture_uvs
from scripts.ui.panels.base import DockPanel

if TYPE_CHECKING:
    import plyunit
    from scripts.core.engine_port import ServiceLocator
    from scripts.services.asset_service import AssetService
    from scripts.services.editor_state_service import EditorStateService
    from scripts.services.history_service import HistoryService
    from scripts.services.project_service import ProjectService

__all__ = ("MapAssetsPanel",)

StatusFilter = Literal["all", "in_tileset", "unused"]

_THUMB_MIN: Final[float] = 32.0
_THUMB_MAX: Final[float] = 128.0
_CARD_PAD: Final[float] = 6.0
_UNUSED_ALPHA: Final[float] = 0.78

_ACTIVE_BORDER_RGBA: Final[tuple[float, float, float, float]] = (
    0.22,
    0.74,
    0.97,
    1.0,
)
_IN_TILESET_BORDER_RGBA: Final[tuple[float, float, float, float]] = (
    0.13,
    0.77,
    0.37,
    0.85,
)
_PENDING_BORDER_RGBA: Final[tuple[float, float, float, float]] = (
    0.96,
    0.62,
    0.04,
    1.0,
)
_BADGE_PHYS_RGBA: Final[tuple[float, float, float, float]] = (0.13, 0.83, 0.93, 1.0)
_BADGE_OVER_RGBA: Final[tuple[float, float, float, float]] = (0.96, 0.62, 0.04, 1.0)
_PILL_BG_RGBA: Final[tuple[float, float, float, float]] = (0.05, 0.07, 0.11, 0.88)
_PILL_TEXT_RGBA: Final[tuple[float, float, float, float]] = (0.92, 0.96, 1.0, 1.0)
_PILL_PENDING_TEXT_RGBA: Final[tuple[float, float, float, float]] = (
    0.99,
    0.82,
    0.35,
    1.0,
)
_CARD_REG_BG_RGBA: Final[tuple[float, float, float, float]] = (0.12, 0.17, 0.25, 1.0)
_CARD_REG_HOVER_RGBA: Final[tuple[float, float, float, float]] = (
    0.17,
    0.23,
    0.33,
    1.0,
)
_CARD_UNUSED_BG_RGBA: Final[tuple[float, float, float, float]] = (
    0.08,
    0.10,
    0.15,
    0.92,
)
_CARD_UNUSED_HOVER_RGBA: Final[tuple[float, float, float, float]] = (
    0.13,
    0.16,
    0.23,
    1.0,
)
_CARD_REG_BG_LIGHT_RGBA: Final[tuple[float, float, float, float]] = (
    0.88,
    0.93,
    0.98,
    1.0,
)
_CARD_REG_HOVER_LIGHT_RGBA: Final[tuple[float, float, float, float]] = (
    0.81,
    0.89,
    0.97,
    1.0,
)
_CARD_UNUSED_BG_LIGHT_RGBA: Final[tuple[float, float, float, float]] = (
    0.93,
    0.94,
    0.96,
    0.96,
)
_CARD_UNUSED_HOVER_LIGHT_RGBA: Final[tuple[float, float, float, float]] = (
    0.87,
    0.89,
    0.93,
    1.0,
)
_MISSING_RGBA: Final[tuple[float, float, float, float]] = (0.95, 0.30, 0.40, 0.85)


def _short_asset_label(asset_id: str) -> str:
    """Extract a compact display name for a texture or spritesheet region ID."""
    if ":" in asset_id:
        tail = asset_id.rsplit(":", 1)[1]
        if tail:
            return tail
    if "/" in asset_id:
        tail = asset_id.rsplit("/", 1)[1]
        if tail:
            return tail
    return asset_id


def _truncate_text(text: str, max_w: float) -> str:
    """Truncate ``text`` with an ellipsis so it fits on a single line."""
    if max_w <= 0.0:
        return ""
    if imgui.calc_text_size(text).x <= max_w:
        return text
    ellipsis = "..."
    if imgui.calc_text_size(ellipsis).x > max_w:
        return ""
    trimmed = text
    while len(trimmed) > 1 and imgui.calc_text_size(f"{trimmed}{ellipsis}").x > max_w:
        trimmed = trimmed[:-1]
    return f"{trimmed}{ellipsis}"


def _fit_thumb_size(src_w: float, src_h: float, max_size: float) -> tuple[float, float]:
    scale = min(max_size / max(1.0, src_w), max_size / max(1.0, src_h))
    return max(1.0, src_w * scale), max(1.0, src_h * scale)


@register_panel("map_assets")
class MapAssetsPanel(DockPanel):
    """Browse all texture assets and paint registered or lazy-registered tiles."""

    title: ClassVar[str] = "Map Assets"

    def __init__(self, services: ServiceLocator) -> None:
        super().__init__(services)
        self._project: ProjectService | None = None
        self._assets: AssetService | None = None
        self._history: HistoryService | None = None
        self._bus: plyunit.EventBus | None = None
        self._editor_state: EditorStateService | None = None
        self._search: str = ""
        self._status_filter: StatusFilter = "all"
        self._sheet_filter: str = "All"

    def bind(
        self,
        *,
        project: ProjectService,
        assets: AssetService,
        history: HistoryService,
        bus: plyunit.EventBus,
        editor_state: EditorStateService,
    ) -> None:
        self._project = project
        self._assets = assets
        self._history = history
        self._bus = bus
        self._editor_state = editor_state

    def select_asset(self, doc: MapDocument, asset_id: str) -> None:
        """Select ``asset_id`` as active brush (registered GID or pending)."""
        existing = doc.find_gid_for_asset(asset_id)
        if existing is not None:
            doc.pending_asset_id = None
            doc.active_gid = existing
            if self._editor_state is not None:
                self._editor_state.editing_physics_gid = existing
        else:
            doc.active_gid = 0
            doc.pending_asset_id = asset_id
            if self._editor_state is not None:
                self._editor_state.editing_physics_gid = None
        doc.inspector_context = "tile"
        if self._bus is not None:
            self._bus.publish(events.MAP_SELECTION_CHANGED, "tile")

    def add_asset_to_tileset(self, doc: MapDocument, asset_id: str) -> int:
        """Explicitly register ``asset_id`` in ``doc.tilesets`` and select it."""
        existing = doc.find_gid_for_asset(asset_id)
        if existing is not None:
            doc.pending_asset_id = None
            doc.active_gid = existing
            if self._editor_state is not None:
                self._editor_state.editing_physics_gid = existing
            doc.inspector_context = "tile"
            if self._bus is not None:
                self._bus.publish(events.MAP_SELECTION_CHANGED, "tile")
            return existing

        new_gid = doc.next_gid()
        entry = TilesetEntryModel(gid=new_gid, asset_id=asset_id)
        doc.pending_asset_id = None
        if self._history is not None:
            self._history.execute(AddTilesetEntriesCommand(doc=doc, entries=[entry]))
        else:
            doc.tilesets[new_gid] = entry
            doc.active_gid = new_gid
            doc.mark_dirty()
        if self._editor_state is not None:
            self._editor_state.editing_physics_gid = new_gid
        doc.inspector_context = "tile"
        if self._bus is not None:
            self._bus.publish(events.MAP_SELECTION_CHANGED, "tile")
        return new_gid

    def draw_content(self) -> None:
        if self._project is None:
            return
        doc = self._project.workspace.active
        if not isinstance(doc, MapDocument):
            imgui.text_disabled("Open a map to browse texture assets.")
            return

        assets = self._assets
        all_ids = assets.list_texture_ids() if assets is not None else []
        gid_map = doc.asset_id_to_gid_map()

        sheet_names: set[str] = set()
        if assets is not None:
            for aid in all_ids:
                sheet = assets.get_texture_sheet_id(aid)
                if sheet:
                    sheet_names.add(sheet)
        sheet_options = ["All", "Standalone", *sorted(sheet_names)]
        if self._sheet_filter not in sheet_options:
            self._sheet_filter = "All"

        in_count = sum(1 for aid in all_ids if aid in gid_map)
        unused_count = len(all_ids) - in_count

        self._draw_toolbar(
            in_count=in_count,
            unused_count=unused_count,
            sheet_options=sheet_options,
        )

        query = self._search.strip().lower()
        filtered: list[str] = []
        for aid in all_ids:
            gid = gid_map.get(aid)
            if self._status_filter == "in_tileset" and gid is None:
                continue
            if self._status_filter == "unused" and gid is not None:
                continue
            sheet = assets.get_texture_sheet_id(aid) if assets is not None else None
            if self._sheet_filter == "Standalone" and sheet is not None:
                continue
            if (
                self._sheet_filter not in ("All", "Standalone")
                and sheet != self._sheet_filter
            ):
                continue
            if query:
                short_name = _short_asset_label(aid).lower()
                gid_match = gid is not None and query == str(gid)
                if (
                    query not in aid.lower()
                    and query not in short_name
                    and not gid_match
                ):
                    continue
            filtered.append(aid)

        imgui.separator()

        thumb_size = max(
            _THUMB_MIN,
            min(_THUMB_MAX, float(self._project.editor.map_assets_thumb_size)),
        )
        card_w = thumb_size + _CARD_PAD * 2.0
        card_h = thumb_size + imgui.get_text_line_height() + _CARD_PAD * 2.0 + 2.0

        with widgets.bordered_child("##map_assets_grid"):
            if not all_ids:
                imgui.text_disabled("No texture assets found in this project.")
            elif not filtered:
                imgui.text_disabled("No assets match the current filters.")
            else:
                avail_w = max(card_w, imgui.get_content_region_avail().x)
                spacing = imgui.get_style().item_spacing.x
                cols = max(1, int((avail_w + spacing) // (card_w + spacing)))
                tw, th = doc.settings.tile_size
                for idx, aid in enumerate(filtered):
                    if idx % cols != 0:
                        imgui.same_line()
                    self._draw_asset_card(
                        doc,
                        aid,
                        gid=gid_map.get(aid),
                        tw=tw,
                        th=th,
                        thumb_size=thumb_size,
                        card_w=card_w,
                        card_h=card_h,
                    )

    def _draw_toolbar(
        self,
        *,
        in_count: int,
        unused_count: int,
        sheet_options: list[str],
    ) -> None:
        assert self._project is not None
        avail_w = max(120.0, imgui.get_content_region_avail().x)
        spacing = imgui.get_style().item_spacing.x
        row_right_x = imgui.get_cursor_screen_pos().x + avail_w

        def _place_inline(item_w: float, gap: float) -> bool:
            if imgui.get_item_rect_max().x + gap + item_w <= row_right_x:
                imgui.same_line(spacing=gap)
                return True
            return False

        search_w = min(190.0, max(96.0, min(avail_w, avail_w * 0.24)))
        changed, next_search = widgets.search_input(
            "##map_assets_search",
            self._search,
            hint="Search assets...",
            width=search_w,
        )
        if changed:
            self._search = next_search

        pill_specs: tuple[tuple[str, StatusFilter], ...] = (
            ("All", "all"),
            (f"In Tileset ({in_count})", "in_tileset"),
            (f"Unused ({unused_count})", "unused"),
        )
        for idx, (label, target) in enumerate(pill_specs):
            gap = spacing if idx == 0 else 4.0
            _place_inline(widgets.button_width(label), gap)
            self._draw_status_pill(label, target)

        sheet_w = min(140.0, max(90.0, min(avail_w, avail_w * 0.18)))
        _place_inline(sheet_w, spacing)
        imgui.set_next_item_width(sheet_w)
        cur_idx = (
            sheet_options.index(self._sheet_filter)
            if self._sheet_filter in sheet_options
            else 0
        )
        combo_changed, next_idx = imgui.combo(
            "##map_assets_sheet", cur_idx, sheet_options
        )
        if combo_changed and 0 <= next_idx < len(sheet_options):
            self._sheet_filter = sheet_options[next_idx]
        if imgui.is_item_hovered():
            imgui.set_tooltip("Filter by spritesheet or standalone images")

        slider_w = min(104.0, avail_w)
        if _place_inline(slider_w, spacing):
            widgets.align_right(slider_w, same_line=False)
        imgui.set_next_item_width(slider_w)
        cur_size = max(
            _THUMB_MIN,
            min(_THUMB_MAX, float(self._project.editor.map_assets_thumb_size)),
        )
        sz_changed, next_size = imgui.slider_float(
            "##map_assets_thumb_size",
            cur_size,
            _THUMB_MIN,
            _THUMB_MAX,
            "%.0f px",
        )
        if sz_changed:
            self._project.editor.map_assets_thumb_size = max(
                _THUMB_MIN, min(_THUMB_MAX, float(next_size))
            )
        if imgui.is_item_deactivated_after_edit() and self._project.project_active:
            self._project.save_editor_config()
        if imgui.is_item_hovered():
            imgui.set_tooltip("Thumbnail size (saved per project in editor.json)")

    def _draw_status_pill(self, label: str, target: StatusFilter) -> None:
        is_active = self._status_filter == target
        if is_active:
            with theme.primary_button():
                if widgets.button(f"{label}##filter_{target}"):
                    self._status_filter = target
        elif widgets.button(f"{label}##filter_{target}"):
            self._status_filter = target

    def _draw_asset_card(
        self,
        doc: MapDocument,
        asset_id: str,
        *,
        gid: int | None,
        tw: int,
        th: int,
        thumb_size: float,
        card_w: float,
        card_h: float,
    ) -> None:
        imgui.push_id(f"asset_{asset_id}")
        pos = imgui.get_cursor_screen_pos()
        end_pos = imgui.ImVec2(pos.x + card_w, pos.y + card_h)
        clicked = imgui.invisible_button("##card", imgui.ImVec2(card_w, card_h))
        hovered = imgui.is_item_hovered()

        entry = doc.tilesets.get(gid) if gid is not None else None
        is_registered = entry is not None
        is_active_gid = is_registered and gid is not None and doc.active_gid == gid
        is_pending = (not is_registered) and doc.pending_asset_id == asset_id

        dl = imgui.get_window_draw_list()
        is_dark = theme.is_dark_theme()
        if is_registered:
            if is_dark:
                bg_rgba = (
                    _CARD_REG_HOVER_RGBA
                    if (hovered or is_active_gid)
                    else _CARD_REG_BG_RGBA
                )
            else:
                bg_rgba = (
                    _CARD_REG_HOVER_LIGHT_RGBA
                    if (hovered or is_active_gid)
                    else _CARD_REG_BG_LIGHT_RGBA
                )
        elif is_dark:
            bg_rgba = (
                _CARD_UNUSED_HOVER_RGBA
                if (hovered or is_pending)
                else _CARD_UNUSED_BG_RGBA
            )
        else:
            bg_rgba = (
                _CARD_UNUSED_HOVER_LIGHT_RGBA
                if (hovered or is_pending)
                else _CARD_UNUSED_BG_LIGHT_RGBA
            )
        dl.add_rect_filled(
            pos, end_pos, imgui.get_color_u32(imgui.ImVec4(*bg_rgba)), 4.0
        )

        tex = self._assets.try_get_asset(asset_id) if self._assets is not None else None
        is_missing = self._assets is not None and tex is None
        src_w = 0.0
        src_h = 0.0
        oversized = False
        thumb_x = pos.x + _CARD_PAD
        thumb_y = pos.y + _CARD_PAD

        if tex is not None:
            uv0, uv1, src_w, src_h = compute_texture_uvs(tex)
            oversized = tile_is_oversized((tw, th), src_w, src_h)
            dw, dh = _fit_thumb_size(src_w, src_h, thumb_size)
            p0 = imgui.ImVec2(
                thumb_x + (thumb_size - dw) * 0.5,
                thumb_y + (thumb_size - dh) * 0.5,
            )
            tint_alpha = 1.0 if (is_registered or is_pending) else _UNUSED_ALPHA
            tint = imgui.get_color_u32(imgui.ImVec4(1.0, 1.0, 1.0, tint_alpha))
            dl.add_image(
                imgui.ImTextureRef(tex.raw_texture.id),  # pyrefly: ignore [missing-attribute]
                p0,
                imgui.ImVec2(p0.x + dw, p0.y + dh),
                uv0,
                uv1,
                tint,
            )
        elif is_missing:
            miss_col = imgui.get_color_u32(imgui.ImVec4(*_MISSING_RGBA))
            dl.add_rect(
                imgui.ImVec2(thumb_x, thumb_y),
                imgui.ImVec2(thumb_x + thumb_size, thumb_y + thumb_size),
                miss_col,
                rounding=3.0,
                flags=0,
                thickness=1.0,
            )
            q_sz = imgui.calc_text_size("?")
            dl.add_text(
                imgui.ImVec2(
                    thumb_x + (thumb_size - q_sz.x) * 0.5,
                    thumb_y + (thumb_size - q_sz.y) * 0.5,
                ),
                miss_col,
                "?",
            )

        # Borders & status badges
        if is_active_gid:
            dl.add_rect(
                pos,
                end_pos,
                imgui.get_color_u32(imgui.ImVec4(*_ACTIVE_BORDER_RGBA)),
                rounding=4.0,
                flags=0,
                thickness=2.0,
            )
        elif is_registered:
            dl.add_rect(
                pos,
                end_pos,
                imgui.get_color_u32(imgui.ImVec4(*_IN_TILESET_BORDER_RGBA)),
                rounding=4.0,
                flags=0,
                thickness=1.5,
            )
        elif is_pending:
            dl.add_rect(
                pos,
                end_pos,
                imgui.get_color_u32(imgui.ImVec4(*_PENDING_BORDER_RGBA)),
                rounding=4.0,
                flags=0,
                thickness=2.0,
            )

        if is_registered and entry is not None:
            self._draw_pill(
                dl, pos.x + 3.0, pos.y + 3.0, f"GID {entry.gid}", pending=False
            )
            if entry.physics is not None:
                dl.add_circle_filled(
                    imgui.ImVec2(end_pos.x - 7.0, pos.y + 7.0),
                    3.5,
                    imgui.get_color_u32(imgui.ImVec4(*_BADGE_PHYS_RGBA)),
                )
            if oversized:
                dl.add_circle_filled(
                    imgui.ImVec2(end_pos.x - 7.0, thumb_y + thumb_size - 3.0),
                    3.0,
                    imgui.get_color_u32(imgui.ImVec4(*_BADGE_OVER_RGBA)),
                )
        elif is_pending:
            self._draw_pill(dl, pos.x + 3.0, pos.y + 3.0, "NEW", pending=True)

        # 1-line truncated short label below thumbnail
        short_name = _short_asset_label(asset_id)
        label = _truncate_text(short_name, card_w - 6.0)
        label_sz = imgui.calc_text_size(label)
        label_x = pos.x + max(3.0, (card_w - label_sz.x) * 0.5)
        label_y = thumb_y + thumb_size + 2.0
        text_col = (
            imgui.get_color_u32(imgui.Col_.text)
            if (is_registered or is_pending)
            else imgui.get_color_u32(imgui.Col_.text_disabled)
        )
        dl.add_text(imgui.ImVec2(label_x, label_y), text_col, label)

        if clicked:
            self.select_asset(doc, asset_id)

        if hovered:
            sheet = (
                self._assets.get_texture_sheet_id(asset_id)
                if self._assets is not None
                else None
            )
            lines = [asset_id, f"Sheet: {sheet or 'Standalone'}"]
            if tex is not None:
                lines.append(f"Size: {round(src_w)}x{round(src_h)} px")
            elif is_missing:
                lines.append("Status: Missing texture")
            if is_registered and entry is not None:
                status = f"Tileset: GID {entry.gid}"
                if entry.physics is not None:
                    status += f" | physics: {entry.physics.shape.get('kind', 'box')}"
                if oversized:
                    status += " | oversized"
                lines.append(status)
            else:
                lines.append("Unused — draw on map to auto-register GID")
            imgui.set_tooltip("\n".join(lines))

        header = (
            f"GID {entry.gid}" if (is_registered and entry is not None) else short_name
        )
        with widgets.context_menu(f"##actx_{asset_id}", header=header) as opened:
            if opened:
                if is_registered and entry is not None:
                    if widgets.menu_item("Edit Physics", icon_slot=False):
                        self.select_asset(doc, asset_id)
                    if (
                        entry.physics is not None
                        and widgets.menu_item("Clear Physics", icon_slot=False)
                        and self._history is not None
                    ):
                        self._history.execute(
                            SetTilePhysicsCommand(
                                doc=doc,
                                gid=entry.gid,
                                old_physics=entry.physics.clone(),
                                new_physics=None,
                                label="Clear Tile Physics",
                            )
                        )
                    imgui.separator()
                    if (
                        widgets.menu_item("Remove from Tileset", icon_slot=False)
                        and self._history is not None
                    ):
                        self._history.execute(
                            RemoveTilesetEntryCommand(doc=doc, gid=entry.gid)
                        )
                else:
                    if widgets.menu_item("Select as Brush", icon_slot=False):
                        self.select_asset(doc, asset_id)
                    if widgets.menu_item("Add to Tileset Now", icon_slot=False):
                        self.add_asset_to_tileset(doc, asset_id)

        imgui.pop_id()

    @staticmethod
    def _draw_pill(
        dl: imgui.ImDrawList,
        x: float,
        y: float,
        text: str,
        *,
        pending: bool,
    ) -> None:
        text_sz = imgui.calc_text_size(text)
        pad_x = 4.0
        pad_y = 1.0
        dl.add_rect_filled(
            imgui.ImVec2(x, y),
            imgui.ImVec2(x + text_sz.x + pad_x * 2.0, y + text_sz.y + pad_y * 2.0),
            imgui.get_color_u32(imgui.ImVec4(*_PILL_BG_RGBA)),
            3.0,
        )
        col = _PILL_PENDING_TEXT_RGBA if pending else _PILL_TEXT_RGBA
        dl.add_text(
            imgui.ImVec2(x + pad_x, y + pad_y),
            imgui.get_color_u32(imgui.ImVec4(*col)),
            text,
        )
