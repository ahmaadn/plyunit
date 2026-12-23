"""Tileset palette panel registered via ``@register_panel``."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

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
from scripts.ui.framework import icons
from scripts.ui.framework.registry import register_panel
from scripts.ui.modals.asset_picker import AssetPickerModal, compute_texture_uvs
from scripts.ui.panels.base import DockPanel

if TYPE_CHECKING:
    import plyunit
    from scripts.core.engine_port import ServiceLocator
    from scripts.services.asset_service import AssetService
    from scripts.services.editor_state_service import EditorStateService
    from scripts.services.history_service import HistoryService
    from scripts.services.project_service import ProjectService

__all__ = ("TilesetPalettePanel",)

_CELL_SIZE = 44.0
_BADGE_PHYS_RGBA = (0.13, 0.83, 0.93, 1.0)
_BADGE_OVER_RGBA = (0.96, 0.62, 0.04, 1.0)
_SELECTED_RGBA = (0.22, 0.74, 0.97, 1.0)


@register_panel("tileset_palette")
class TilesetPalettePanel(DockPanel):
    """Browse, add, search, and pick tile GIDs for painting."""

    title: ClassVar[str] = "Tileset"

    def __init__(self, services: ServiceLocator) -> None:
        super().__init__(services)
        self._project: ProjectService | None = None
        self._assets: AssetService | None = None
        self._history: HistoryService | None = None
        self._bus: plyunit.EventBus | None = None
        self._editor_state: EditorStateService | None = None
        self._search: str = ""
        self._picker = AssetPickerModal(modal_id="Add Tiles to Map")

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
        self._picker.bind_assets(assets)

    def add_asset_ids(self, asset_ids: list[str]) -> None:
        if self._project is None or self._history is None or not asset_ids:
            return
        doc = self._project.workspace.active
        if not isinstance(doc, MapDocument):
            return
        existing_ids = {e.asset_id for e in doc.tilesets.values()}
        next_gid = doc.next_gid()
        new_entries: list[TilesetEntryModel] = []
        for aid in asset_ids:
            if aid in existing_ids:
                continue
            new_entries.append(TilesetEntryModel(gid=next_gid, asset_id=aid))
            existing_ids.add(aid)
            next_gid += 1
        if new_entries:
            doc.pending_asset_id = None
            self._history.execute(
                AddTilesetEntriesCommand(doc=doc, entries=new_entries)
            )
            if self._editor_state is not None:
                self._editor_state.editing_physics_gid = new_entries[0].gid
            doc.inspector_context = "tile"
            if self._bus is not None:
                self._bus.publish(events.MAP_SELECTION_CHANGED, "tile")

    def draw_content(self) -> None:
        if self._project is None:
            return
        doc = self._project.workspace.active
        if not isinstance(doc, MapDocument):
            imgui.text_disabled("Open a map to manage tiles.")
            return

        if widgets.button(
            icons.with_icon(icons.ADD, "Add Tiles..."),
            tooltip="Add textures or spritesheet regions to this map's tileset",
        ):
            self._picker.open("multi", self.add_asset_ids)

        changed, text = widgets.search_input(
            "##tileset_search", self._search, hint="Filter tiles..."
        )
        if changed:
            self._search = text

        imgui.separator()

        needle = self._search.strip().lower()
        entries = [
            doc.tilesets[gid]
            for gid in sorted(doc.tilesets.keys())
            if not needle
            or needle in doc.tilesets[gid].asset_id.lower()
            or needle == str(gid)
        ]

        with widgets.bordered_child("##tileset_grid"):
            if not entries:
                imgui.text_disabled("No tiles in palette.")
            else:
                avail_w = max(_CELL_SIZE, imgui.get_content_region_avail().x)
                spacing = imgui.get_style().item_spacing.x
                cols = max(1, int((avail_w + spacing) // (_CELL_SIZE + spacing)))
                tw, th = doc.settings.tile_size

                for idx, entry in enumerate(entries):
                    if idx % cols != 0:
                        imgui.same_line()
                    self._draw_tile_cell(doc, entry, tw, th)

        self._picker.draw()

    def _draw_tile_cell(
        self, doc: MapDocument, entry: TilesetEntryModel, tw: int, th: int
    ) -> None:
        imgui.push_id(f"gid_{entry.gid}")
        pos = imgui.get_cursor_screen_pos()
        is_selected = doc.active_gid == entry.gid
        clicked = imgui.invisible_button("##cell", imgui.ImVec2(_CELL_SIZE, _CELL_SIZE))
        hovered = imgui.is_item_hovered()

        dl = imgui.get_window_draw_list()
        bg_col = imgui.get_color_u32(
            imgui.ImVec4(0.16, 0.22, 0.30, 1.0)
            if (is_selected or hovered)
            else imgui.ImVec4(0.09, 0.12, 0.18, 1.0)
        )
        end_pos = imgui.ImVec2(pos.x + _CELL_SIZE, pos.y + _CELL_SIZE)
        dl.add_rect_filled(pos, end_pos, bg_col, 4.0)

        oversized = False
        tex = (
            self._assets.try_get_asset(entry.asset_id)
            if self._assets is not None
            else None
        )
        is_missing = self._assets is not None and tex is None
        if tex is not None:
            uv0, uv1, src_w, src_h = compute_texture_uvs(tex)
            oversized = tile_is_oversized((tw, th), src_w, src_h)
            if src_w > 0.0 and src_h > 0.0:
                pad = 4.0
                scale = min(
                    (_CELL_SIZE - pad * 2) / src_w,
                    (_CELL_SIZE - pad * 2) / src_h,
                )
                dw = src_w * scale
                dh = src_h * scale
                p0 = imgui.ImVec2(
                    pos.x + (_CELL_SIZE - dw) * 0.5,
                    pos.y + (_CELL_SIZE - dh) * 0.5,
                )
                dl.add_image(
                    imgui.ImTextureRef(tex.raw_texture.id),  # pyrefly: ignore [missing-attribute]
                    p0,
                    imgui.ImVec2(p0.x + dw, p0.y + dh),
                    uv0,
                    uv1,
                )
        elif is_missing:
            miss_col = imgui.get_color_u32(imgui.ImVec4(0.95, 0.3, 0.4, 0.85))
            dl.add_rect(
                pos,
                end_pos,
                miss_col,
                rounding=4.0,
                flags=0,
                thickness=1.0,
            )
            text_sz = imgui.calc_text_size("?")
            dl.add_text(
                imgui.ImVec2(
                    pos.x + (_CELL_SIZE - text_sz.x) * 0.5,
                    pos.y + (_CELL_SIZE - text_sz.y) * 0.5,
                ),
                miss_col,
                "?",
            )

        if is_selected:
            dl.add_rect(
                pos,
                end_pos,
                imgui.get_color_u32(imgui.ImVec4(*_SELECTED_RGBA)),
                rounding=4.0,
                flags=0,
                thickness=2.0,
            )

        # Tiny status dots for configured physics & oversized tiles
        if entry.physics is not None:
            dl.add_circle_filled(
                imgui.ImVec2(pos.x + _CELL_SIZE - 7.0, pos.y + 7.0),
                3.5,
                imgui.get_color_u32(imgui.ImVec4(*_BADGE_PHYS_RGBA)),
            )
        if oversized:
            dl.add_circle_filled(
                imgui.ImVec2(pos.x + 7.0, pos.y + 7.0),
                3.0,
                imgui.get_color_u32(imgui.ImVec4(*_BADGE_OVER_RGBA)),
            )

        if clicked:
            doc.pending_asset_id = None
            doc.active_gid = entry.gid
            if self._editor_state is not None:
                self._editor_state.editing_physics_gid = entry.gid
            doc.inspector_context = "tile"
            if self._bus is not None:
                self._bus.publish(events.MAP_SELECTION_CHANGED, "tile")

        if hovered:
            extra = []
            if is_missing:
                extra.append("missing asset")
            if entry.physics is not None:
                extra.append(f"physics:{entry.physics.shape.get('kind', 'box')}")
            if oversized:
                extra.append("oversized")
            suffix = f"\n({', '.join(extra)})" if extra else ""
            imgui.set_tooltip(f"GID {entry.gid}: {entry.asset_id}{suffix}")

        with widgets.context_menu(
            f"##tctx_{entry.gid}", header=f"GID {entry.gid}"
        ) as opened:
            if opened:
                if widgets.menu_item("Edit Physics", icon_slot=False):
                    doc.pending_asset_id = None
                    doc.active_gid = entry.gid
                    if self._editor_state is not None:
                        self._editor_state.editing_physics_gid = entry.gid
                    doc.inspector_context = "tile"
                    if self._bus is not None:
                        self._bus.publish(events.MAP_SELECTION_CHANGED, "tile")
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
                    widgets.menu_item("Remove Tile", icon_slot=False)
                    and self._history is not None
                ):
                    self._history.execute(
                        RemoveTilesetEntryCommand(doc=doc, gid=entry.gid)
                    )

        imgui.pop_id()
