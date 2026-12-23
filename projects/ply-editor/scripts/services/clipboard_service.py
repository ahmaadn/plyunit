"""Editor clipboard service for tile-rect and map-object copy/paste/duplicate."""

from __future__ import annotations

from dataclasses import dataclass

import plyunit
from scripts.core.commands.map_commands import (
    PaintTilesCommand,
    PasteObjectsCommand,
)
from scripts.core.models.map_document import MapDocument, MapObjectModel

__all__ = ("ClipboardService", "ObjectsClipboard", "TileRectClipboard")


@dataclass(slots=True)
class TileRectClipboard:
    """Rectangular region of tile GIDs captured from a single layer."""

    width: int
    height: int
    gids: list[int]
    layer_id: str
    source_doc_id: int | None = None


@dataclass(slots=True)
class ObjectsClipboard:
    """Cloned list of map objects."""

    objects: list[MapObjectModel]


class ClipboardService(plyunit.ServiceUnit):
    """Stores tile-rect and map-object clipboard payloads."""

    def __init__(self) -> None:
        super().__init__("ClipboardService", tags={"service", "clipboard"})
        self._tiles: TileRectClipboard | None = None
        self._objects: ObjectsClipboard | None = None
        self._last_kind: str | None = None

    @property
    def has_tiles(self) -> bool:
        return self._tiles is not None

    @property
    def has_objects(self) -> bool:
        return self._objects is not None

    @property
    def has_content(self) -> bool:
        return self._tiles is not None or self._objects is not None

    @property
    def last_kind(self) -> str | None:
        return self._last_kind

    @property
    def tiles_payload(self) -> TileRectClipboard | None:
        return self._tiles

    @property
    def objects_payload(self) -> ObjectsClipboard | None:
        return self._objects

    def clear(self) -> None:
        self._tiles = None
        self._objects = None
        self._last_kind = None

    def copy_tiles(
        self,
        doc: MapDocument,
        layer_id: str,
        rect: tuple[int, int, int, int],
    ) -> bool:
        """Copy a tile rectangle ``(x0, y0, w, h)`` from ``layer_id``."""
        x0, y0, w, h = rect
        if w <= 0 or h <= 0:
            return False
        gids: list[int] = []
        for dy in range(h):
            for dx in range(w):
                gids.append(doc.get_tile(layer_id, x0 + dx, y0 + dy))
        self._tiles = TileRectClipboard(
            width=w,
            height=h,
            gids=gids,
            layer_id=layer_id,
            source_doc_id=id(doc),
        )
        self._last_kind = "tiles"
        return True

    def snapshot_tiles_for_doc(self, doc: MapDocument) -> list[int] | None:
        """Return a copy of clipboard tile GIDs when copied from ``doc``."""
        if self._tiles is None or self._tiles.source_doc_id != id(doc):
            return None
        return list(self._tiles.gids)

    def remap_tiles_for_doc(
        self,
        doc: MapDocument,
        gid_map: dict[int, int],
        removed_gids: set[int],
    ) -> None:
        """Remap or clear clipboard tile GIDs belonging to ``doc``."""
        if self._tiles is None or self._tiles.source_doc_id != id(doc):
            return
        self._tiles.gids = [
            0 if g == 0 else gid_map.get(g, 0 if g in removed_gids else g)
            for g in self._tiles.gids
        ]

    def restore_tiles_for_doc(
        self, doc: MapDocument, saved_gids: list[int] | None
    ) -> None:
        """Restore clipboard tile GIDs from a snapshot belonging to ``doc``."""
        if (
            saved_gids is None
            or self._tiles is None
            or self._tiles.source_doc_id != id(doc)
            or len(self._tiles.gids) != len(saved_gids)
        ):
            return
        self._tiles.gids = list(saved_gids)

    def paste_tiles_at(
        self,
        doc: MapDocument,
        target_gx: int,
        target_gy: int,
        *,
        layer_id: str | None = None,
    ) -> PaintTilesCommand | None:
        """Build a ``PaintTilesCommand`` stamping copied tiles at ``(gx, gy)``."""
        payload = self._tiles
        if payload is None:
            return None
        dest_layer = layer_id or doc.active_layer_id
        changes: dict[tuple[str, int, int], tuple[int, int]] = {}
        for dy in range(payload.height):
            for dx in range(payload.width):
                new_gid = payload.gids[dy * payload.width + dx]
                gx = target_gx + dx
                gy = target_gy + dy
                old_gid = doc.get_tile(dest_layer, gx, gy)
                if old_gid != new_gid:
                    changes[(dest_layer, gx, gy)] = (old_gid, new_gid)
        if not changes:
            return None
        return PaintTilesCommand(doc=doc, changes=changes, label="Paste Tiles")

    def copy_objects(self, doc: MapDocument, indices: list[int]) -> bool:
        """Copy the specified map object indices into the clipboard."""
        copied = [
            doc.objects[i].clone()
            for i in sorted(set(indices))
            if 0 <= i < len(doc.objects)
        ]
        if not copied:
            return False
        self._objects = ObjectsClipboard(objects=copied)
        self._last_kind = "objects"
        return True

    def paste_objects(
        self,
        doc: MapDocument,
        *,
        offset_xy: tuple[float, float] | None = None,
    ) -> PasteObjectsCommand | None:
        """Build a ``PasteObjectsCommand`` cloning clipboard objects with offset."""
        payload = self._objects
        if payload is None or not payload.objects:
            return None
        ox, oy = (
            offset_xy
            if offset_xy is not None
            else (
                float(doc.settings.tile_size[0]),
                float(doc.settings.tile_size[1]),
            )
        )
        clones: list[MapObjectModel] = []
        for obj in payload.objects:
            clone = obj.clone()
            clone.world_x += ox
            clone.world_y += oy
            clones.append(clone)
        return PasteObjectsCommand(doc=doc, objects=clones, label="Paste Objects")
