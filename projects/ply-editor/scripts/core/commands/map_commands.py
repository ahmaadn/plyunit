"""Undoable commands for tilemap editing (tiles, layers, physics, objects, settings)."""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass, field

from scripts.core.command import Command
from scripts.core.models.map_document import (
    ChunkModel,
    GidOptimizationPlan,
    LayerMetaModel,
    MapDocument,
    MapObjectModel,
    MapSettingsModel,
    TilePhysicsModel,
    TilesetEntryModel,
)

__all__ = (
    "AddLayerCommand",
    "AddObjectCommand",
    "AddTilesetEntriesCommand",
    "ClearEmptyChunksCommand",
    "DeleteLayerCommand",
    "DeleteObjectsCommand",
    "MoveObjectsCommand",
    "OptimizeGidsCommand",
    "PaintTilesCommand",
    "PasteObjectsCommand",
    "RemoveTilesetEntryCommand",
    "RenameLayerCommand",
    "SetTilePhysicsCommand",
    "UpdateLayerMetaCommand",
    "UpdateMapSettingsCommand",
    "UpdateObjectCommand",
)


def _clear_baked_for_layer(doc: MapDocument, layer_id: str) -> None:
    """Drop stale baked physics cache for ``layer_id`` across all chunks."""
    for chunk in doc.chunks.values():
        chunk.baked_physics.pop(layer_id, None)


def _clear_baked_for_gid(doc: MapDocument, gid: int) -> None:
    """Drop stale baked physics cache for chunk layers referencing ``gid``."""
    for chunk in doc.chunks.values():
        for layer_id, arr in chunk.layers.items():
            if gid in arr:
                chunk.baked_physics.pop(layer_id, None)


def _clear_all_baked(doc: MapDocument) -> None:
    """Drop all cached baked physics (e.g. when ``tile_size`` changes)."""
    for chunk in doc.chunks.values():
        chunk.baked_physics.clear()


@dataclass
class PaintTilesCommand(Command):
    """Apply a batch of tile edits (paint stroke, erase, fill, rect, paste)."""

    doc: MapDocument
    changes: dict[tuple[str, int, int], tuple[int, int]]
    label: str = "Paint Tiles"

    def execute(self) -> None:
        affected: set[tuple[str, str]] = set()
        for (layer_id, gx, gy), (_old_gid, new_gid) in self.changes.items():
            key, _cx, _cy, _lx, _ly = self.doc.chunk_key_for_grid(gx, gy)
            self.doc.set_tile(layer_id, gx, gy, new_gid)
            affected.add((key, layer_id))
        for key, layer_id in affected:
            chunk = self.doc.chunks.get(key)
            if chunk is not None:
                chunk.baked_physics.pop(layer_id, None)
        if self.changes:
            self.doc.mark_dirty()

    def undo(self) -> None:
        affected: set[tuple[str, str]] = set()
        for (layer_id, gx, gy), (old_gid, _new_gid) in self.changes.items():
            key, _cx, _cy, _lx, _ly = self.doc.chunk_key_for_grid(gx, gy)
            self.doc.set_tile(layer_id, gx, gy, old_gid)
            affected.add((key, layer_id))
        for key, layer_id in affected:
            chunk = self.doc.chunks.get(key)
            if chunk is not None:
                chunk.baked_physics.pop(layer_id, None)
        if self.changes:
            self.doc.mark_dirty()

    def merge(self, newer: Command) -> bool:
        if not isinstance(newer, PaintTilesCommand) or newer.doc is not self.doc:
            return False
        for key, (old_gid, new_gid) in newer.changes.items():
            if key in self.changes:
                orig_old = self.changes[key][0]
                if orig_old == new_gid:
                    del self.changes[key]
                else:
                    self.changes[key] = (orig_old, new_gid)
            else:
                self.changes[key] = (old_gid, new_gid)
        return True


@dataclass
class AddLayerCommand(Command):
    """Add a new tile layer (optionally copying tile data from another layer)."""

    doc: MapDocument
    layer_id: str
    meta: LayerMetaModel
    label: str = "Add Layer"
    copy_from_layer_id: str | None = None
    _prev_active: str = field(default="", init=False)

    def execute(self) -> None:
        self._prev_active = self.doc.active_layer_id
        self.doc.layers[self.layer_id] = self.meta.clone()
        copied_keys: list[str] = []
        if self.copy_from_layer_id is not None:
            for key, chunk in self.doc.chunks.items():
                src_arr = chunk.layers.get(self.copy_from_layer_id)
                if src_arr is not None:
                    chunk.layers[self.layer_id] = list(src_arr)
                    copied_keys.append(key)
        self.doc.active_layer_id = self.layer_id
        self.doc.mark_dirty()
        for key in copied_keys:
            self.doc.mark_chunk_layer_dirty(key, self.layer_id)

    def undo(self) -> None:
        self.doc.layers.pop(self.layer_id, None)
        dirty_keys: list[str] = []
        if self.copy_from_layer_id is not None:
            for key in list(self.doc.chunks.keys()):
                chunk = self.doc.chunks[key]
                if self.layer_id in chunk.layers:
                    dirty_keys.append(key)
                chunk.layers.pop(self.layer_id, None)
                chunk.baked_physics.pop(self.layer_id, None)
        self.doc.active_layer_id = self._prev_active
        self.doc.ensure_active_layer()
        self.doc.mark_dirty()
        for key in dirty_keys:
            self.doc.mark_chunk_layer_dirty(key, self.layer_id)


@dataclass
class DeleteLayerCommand(Command):
    """Delete a tile layer and all its chunk tile arrays (restorable on undo)."""

    doc: MapDocument
    layer_id: str
    label: str = "Delete Layer"
    _saved_meta: LayerMetaModel | None = field(default=None, init=False)
    _saved_chunks: dict[str, tuple[int, int, list[int]]] = field(
        default_factory=dict, init=False
    )
    _prev_active: str = field(default="", init=False)

    def execute(self) -> None:
        meta = self.doc.layers.pop(self.layer_id, None)
        if meta is None:
            return
        self._saved_meta = meta.clone()
        self._prev_active = self.doc.active_layer_id
        self._saved_chunks.clear()
        for key in list(self.doc.chunks.keys()):
            chunk = self.doc.chunks[key]
            arr = chunk.layers.pop(self.layer_id, None)
            if arr is not None:
                self._saved_chunks[key] = (chunk.chunk_x, chunk.chunk_y, list(arr))
                chunk.baked_physics.pop(self.layer_id, None)
        self.doc.ensure_active_layer()
        self.doc.mark_dirty()
        for key in self._saved_chunks:
            self.doc.mark_chunk_layer_dirty(key, self.layer_id)

    def undo(self) -> None:
        if self._saved_meta is None:
            return
        self.doc.layers[self.layer_id] = self._saved_meta.clone()
        for key, (cx, cy, arr) in self._saved_chunks.items():
            chunk = self.doc.chunks.get(key)
            if chunk is None:
                chunk = ChunkModel(chunk_x=cx, chunk_y=cy, encoding=None, layers={})
                self.doc.chunks[key] = chunk
            chunk.layers[self.layer_id] = list(arr)
        self.doc.active_layer_id = self._prev_active or self.layer_id
        self.doc.mark_dirty()
        for key in self._saved_chunks:
            self.doc.mark_chunk_layer_dirty(key, self.layer_id)


@dataclass
class UpdateLayerMetaCommand(Command):
    """Replace metadata for a layer, coalescing drag/slider edits."""

    doc: MapDocument
    layer_id: str
    old_meta: LayerMetaModel
    new_meta: LayerMetaModel
    label: str = "Update Layer"

    def execute(self) -> None:
        if self.layer_id in self.doc.layers:
            if self.old_meta.physics_enabled != self.new_meta.physics_enabled:
                _clear_baked_for_layer(self.doc, self.layer_id)
            self.doc.layers[self.layer_id] = self.new_meta.clone()
            self.doc.mark_dirty()

    def undo(self) -> None:
        if self.layer_id in self.doc.layers:
            if self.old_meta.physics_enabled != self.new_meta.physics_enabled:
                _clear_baked_for_layer(self.doc, self.layer_id)
            self.doc.layers[self.layer_id] = self.old_meta.clone()
            self.doc.mark_dirty()

    def merge(self, newer: Command) -> bool:
        if (
            not isinstance(newer, UpdateLayerMetaCommand)
            or newer.doc is not self.doc
            or newer.layer_id != self.layer_id
        ):
            return False
        self.new_meta = newer.new_meta.clone()
        return True


@dataclass
class RenameLayerCommand(Command):
    """Rename a layer's display name."""

    doc: MapDocument
    layer_id: str
    old_name: str
    new_name: str
    label: str = "Rename Layer"

    def execute(self) -> None:
        meta = self.doc.layers.get(self.layer_id)
        if meta is not None:
            meta.name = self.new_name
            self.doc.mark_dirty()

    def undo(self) -> None:
        meta = self.doc.layers.get(self.layer_id)
        if meta is not None:
            meta.name = self.old_name
            self.doc.mark_dirty()


@dataclass
class AddTilesetEntriesCommand(Command):
    """Add one or more tileset entries (assigning consecutive GIDs)."""

    doc: MapDocument
    entries: list[TilesetEntryModel]
    label: str = "Add Tiles"
    _prev_active_gid: int = field(default=0, init=False)

    def execute(self) -> None:
        if not self.entries:
            return
        self._prev_active_gid = self.doc.active_gid
        for entry in self.entries:
            self.doc.tilesets[entry.gid] = entry.clone()
        self.doc.active_gid = self.entries[0].gid
        self.doc.mark_dirty()

    def undo(self) -> None:
        if not self.entries:
            return
        for entry in self.entries:
            self.doc.tilesets.pop(entry.gid, None)
        if self.doc.active_gid not in self.doc.tilesets:
            self.doc.active_gid = (
                self._prev_active_gid
                if self._prev_active_gid in self.doc.tilesets
                else 0
            )
        self.doc.mark_dirty()


@dataclass
class RemoveTilesetEntryCommand(Command):
    """Remove a tileset entry (clearing references from chunks optionally)."""

    doc: MapDocument
    gid: int
    label: str = "Remove Tile"
    _saved_entry: TilesetEntryModel | None = field(default=None, init=False)
    _cleared_cells: list[tuple[str, int, int]] = field(default_factory=list, init=False)
    _prev_active_gid: int = field(default=0, init=False)

    def execute(self) -> None:
        entry = self.doc.tilesets.pop(self.gid, None)
        if entry is None:
            return
        self._saved_entry = entry.clone()
        self._prev_active_gid = self.doc.active_gid
        self._cleared_cells.clear()
        cs = max(1, int(self.doc.settings.chunk_size))
        for chunk in list(self.doc.chunks.values()):
            for layer_id, arr in list(chunk.layers.items()):
                for idx, val in enumerate(arr):
                    if val == self.gid:
                        gx = chunk.chunk_x * cs + (idx % cs)
                        gy = chunk.chunk_y * cs + (idx // cs)
                        self._cleared_cells.append((layer_id, gx, gy))
        for layer_id, gx, gy in self._cleared_cells:
            self.doc.set_tile(layer_id, gx, gy, 0)
        if self.doc.active_gid == self.gid:
            self.doc.active_gid = 0
        self.doc.mark_dirty()

    def undo(self) -> None:
        if self._saved_entry is None:
            return
        self.doc.tilesets[self.gid] = self._saved_entry.clone()
        for layer_id, gx, gy in self._cleared_cells:
            self.doc.set_tile(layer_id, gx, gy, self.gid)
        self.doc.active_gid = self._prev_active_gid
        self.doc.mark_dirty()


@dataclass
class SetTilePhysicsCommand(Command):
    """Set or clear physics data for a single GID."""

    doc: MapDocument
    gid: int
    old_physics: TilePhysicsModel | None
    new_physics: TilePhysicsModel | None
    label: str = "Edit Tile Physics"

    def execute(self) -> None:
        entry = self.doc.tilesets.get(self.gid)
        if entry is None:
            return
        entry.physics = (
            self.new_physics.clone() if self.new_physics is not None else None
        )
        _clear_baked_for_gid(self.doc, self.gid)
        self.doc.mark_dirty()

    def undo(self) -> None:
        entry = self.doc.tilesets.get(self.gid)
        if entry is None:
            return
        entry.physics = (
            self.old_physics.clone() if self.old_physics is not None else None
        )
        _clear_baked_for_gid(self.doc, self.gid)
        self.doc.mark_dirty()

    def merge(self, newer: Command) -> bool:
        if (
            not isinstance(newer, SetTilePhysicsCommand)
            or newer.doc is not self.doc
            or newer.gid != self.gid
        ):
            return False
        self.new_physics = (
            newer.new_physics.clone() if newer.new_physics is not None else None
        )
        return True


@dataclass
class AddObjectCommand(Command):
    """Append a map object and select it."""

    doc: MapDocument
    obj: MapObjectModel
    label: str = "Add Object"
    _inserted_index: int = field(default=-1, init=False)
    _prev_selection: list[int] = field(default_factory=list, init=False)

    def execute(self) -> None:
        self._prev_selection = list(self.doc.selected_object_indices)
        self._inserted_index = len(self.doc.objects)
        self.doc.objects.append(self.obj.clone())
        self.doc.selected_object_indices = [self._inserted_index]
        self.doc.mark_dirty()

    def undo(self) -> None:
        if 0 <= self._inserted_index < len(self.doc.objects):
            self.doc.objects.pop(self._inserted_index)
        self.doc.selected_object_indices = [
            i for i in self._prev_selection if 0 <= i < len(self.doc.objects)
        ]
        self.doc.mark_dirty()


@dataclass
class PasteObjectsCommand(Command):
    """Append multiple cloned objects and select them."""

    doc: MapDocument
    objects: list[MapObjectModel]
    label: str = "Paste Objects"
    _start_index: int = field(default=0, init=False)
    _prev_selection: list[int] = field(default_factory=list, init=False)

    def execute(self) -> None:
        if not self.objects:
            return
        self._prev_selection = list(self.doc.selected_object_indices)
        self._start_index = len(self.doc.objects)
        for obj in self.objects:
            self.doc.objects.append(obj.clone())
        self.doc.selected_object_indices = list(
            range(self._start_index, self._start_index + len(self.objects))
        )
        self.doc.mark_dirty()

    def undo(self) -> None:
        if not self.objects:
            return
        del self.doc.objects[self._start_index : self._start_index + len(self.objects)]
        self.doc.selected_object_indices = [
            i for i in self._prev_selection if 0 <= i < len(self.doc.objects)
        ]
        self.doc.mark_dirty()


@dataclass
class DeleteObjectsCommand(Command):
    """Delete selected objects by index (restored at original indices on undo)."""

    doc: MapDocument
    indices: list[int]
    label: str = "Delete Objects"
    _removed: list[tuple[int, MapObjectModel]] = field(default_factory=list, init=False)
    _prev_selection: list[int] = field(default_factory=list, init=False)

    def execute(self) -> None:
        valid = sorted({i for i in self.indices if 0 <= i < len(self.doc.objects)})
        if not valid:
            return
        self._prev_selection = list(self.doc.selected_object_indices)
        self._removed = [(i, self.doc.objects[i].clone()) for i in valid]
        for i in reversed(valid):
            del self.doc.objects[i]
        self.doc.selected_object_indices = []
        self.doc.mark_dirty()

    def undo(self) -> None:
        if not self._removed:
            return
        for idx, obj in self._removed:
            self.doc.objects.insert(idx, obj.clone())
        self.doc.selected_object_indices = list(self._prev_selection)
        self.doc.mark_dirty()


@dataclass
class MoveObjectsCommand(Command):
    """Move one or more objects by ``(dx, dy)`` in world pixels."""

    doc: MapDocument
    moves: dict[int, tuple[tuple[float, float], tuple[float, float]]]
    label: str = "Move Objects"

    def execute(self) -> None:
        for idx, (_old_pos, (nx, ny)) in self.moves.items():
            if 0 <= idx < len(self.doc.objects):
                self.doc.objects[idx].world_x = float(nx)
                self.doc.objects[idx].world_y = float(ny)
        if self.moves:
            self.doc.mark_dirty()

    def undo(self) -> None:
        for idx, ((ox, oy), _new_pos) in self.moves.items():
            if 0 <= idx < len(self.doc.objects):
                self.doc.objects[idx].world_x = float(ox)
                self.doc.objects[idx].world_y = float(oy)
        if self.moves:
            self.doc.mark_dirty()

    def merge(self, newer: Command) -> bool:
        if not isinstance(newer, MoveObjectsCommand) or newer.doc is not self.doc:
            return False
        if set(newer.moves.keys()) != set(self.moves.keys()):
            return False
        for idx, (_old_pos, new_pos) in newer.moves.items():
            self.moves[idx] = (self.moves[idx][0], new_pos)
        return True


@dataclass
class UpdateObjectCommand(Command):
    """Replace an object's fields (type, position, properties)."""

    doc: MapDocument
    index: int
    old_obj: MapObjectModel
    new_obj: MapObjectModel
    label: str = "Update Object"

    def execute(self) -> None:
        if 0 <= self.index < len(self.doc.objects):
            self.doc.objects[self.index] = self.new_obj.clone()
            self.doc.mark_dirty()

    def undo(self) -> None:
        if 0 <= self.index < len(self.doc.objects):
            self.doc.objects[self.index] = self.old_obj.clone()
            self.doc.mark_dirty()

    def merge(self, newer: Command) -> bool:
        if (
            not isinstance(newer, UpdateObjectCommand)
            or newer.doc is not self.doc
            or newer.index != self.index
        ):
            return False
        self.new_obj = newer.new_obj.clone()
        return True


@dataclass
class UpdateMapSettingsCommand(Command):
    """Update map settings, safely re-chunking tiles when ``chunk_size`` changes."""

    doc: MapDocument
    old_settings: MapSettingsModel
    new_settings: MapSettingsModel
    label: str = "Update Map Settings"
    _prev_chunks: dict[str, ChunkModel] | None = field(default=None, init=False)

    def _rechunk(self, target_chunk_size: int) -> None:
        old_cs = max(1, int(self.doc.settings.chunk_size))
        new_cs = max(1, int(target_chunk_size))
        if old_cs == new_cs:
            return
        tiles: list[tuple[str, int, int, int]] = []
        for chunk in self.doc.chunks.values():
            for layer_id, arr in chunk.layers.items():
                for idx, gid in enumerate(arr):
                    if gid != 0:
                        gx = chunk.chunk_x * old_cs + (idx % old_cs)
                        gy = chunk.chunk_y * old_cs + (idx // old_cs)
                        tiles.append((layer_id, gx, gy, gid))
        self.doc.chunks.clear()
        self.doc.settings.chunk_size = new_cs
        for layer_id, gx, gy, gid in tiles:
            self.doc.set_tile(layer_id, gx, gy, gid)

    def execute(self) -> None:
        if self.old_settings.chunk_size != self.new_settings.chunk_size:
            self._prev_chunks = {
                k: ChunkModel(
                    chunk_x=v.chunk_x,
                    chunk_y=v.chunk_y,
                    encoding=v.encoding,
                    layers={lid: list(arr) for lid, arr in v.layers.items()},
                    baked_physics={},
                )
                for k, v in self.doc.chunks.items()
            }
            self._rechunk(self.new_settings.chunk_size)
        self.doc.settings = self.new_settings.clone()
        if self.old_settings.tile_size != self.new_settings.tile_size:
            _clear_all_baked(self.doc)
        if (
            self.old_settings.tile_size != self.new_settings.tile_size
            or self.old_settings.chunk_size != self.new_settings.chunk_size
        ):
            self.doc.mark_global_visual_dirty()
        self.doc.mark_dirty()

    def undo(self) -> None:
        if self._prev_chunks is not None:
            self.doc.chunks = {
                k: ChunkModel(
                    chunk_x=v.chunk_x,
                    chunk_y=v.chunk_y,
                    encoding=v.encoding,
                    layers={lid: list(arr) for lid, arr in v.layers.items()},
                    baked_physics={},
                )
                for k, v in self._prev_chunks.items()
            }
            self._prev_chunks = None
        self.doc.settings = self.old_settings.clone()
        if self.old_settings.tile_size != self.new_settings.tile_size:
            _clear_all_baked(self.doc)
        if (
            self.old_settings.tile_size != self.new_settings.tile_size
            or self.old_settings.chunk_size != self.new_settings.chunk_size
        ):
            self.doc.mark_global_visual_dirty()
        self.doc.mark_dirty()


@dataclass
class ClearEmptyChunksCommand(Command):
    """Remove all completely empty chunks from a map document (undoable)."""

    doc: MapDocument
    label: str = "Clear Empty Chunks"
    cleared_count: int = field(default=0, init=False)
    _saved_chunks: dict[str, ChunkModel] = field(default_factory=dict, init=False)
    _saved_layer_revs: dict[str, dict[str, int]] = field(
        default_factory=dict, init=False
    )

    def execute(self) -> None:
        empty_keys = self.doc.empty_chunk_keys()
        self._saved_chunks.clear()
        self._saved_layer_revs.clear()
        if not empty_keys:
            self.cleared_count = 0
            return
        for key in empty_keys:
            chunk = self.doc.chunks.pop(key)
            self._saved_chunks[key] = ChunkModel(
                chunk_x=chunk.chunk_x,
                chunk_y=chunk.chunk_y,
                encoding=chunk.encoding,
                layers={lid: list(arr) for lid, arr in chunk.layers.items()},
                baked_physics=copy.deepcopy(chunk.baked_physics),
            )
            layer_revs = self.doc._chunk_layer_revs.pop(key, None)
            if layer_revs is not None:
                self._saved_layer_revs[key] = dict(layer_revs)
        self.cleared_count = len(self._saved_chunks)
        self.doc.invalidate_caches()
        self.doc.mark_dirty()

    def undo(self) -> None:
        if not self._saved_chunks:
            return
        for key, chunk in self._saved_chunks.items():
            self.doc.chunks[key] = ChunkModel(
                chunk_x=chunk.chunk_x,
                chunk_y=chunk.chunk_y,
                encoding=chunk.encoding,
                layers={lid: list(arr) for lid, arr in chunk.layers.items()},
                baked_physics=copy.deepcopy(chunk.baked_physics),
            )
            layer_revs = self._saved_layer_revs.get(key)
            if layer_revs is not None:
                self.doc._chunk_layer_revs[key] = dict(layer_revs)
        self.doc.invalidate_caches()
        self.doc.mark_dirty()


@dataclass
class OptimizeGidsCommand(Command):
    """Prune unused GIDs, merge duplicate asset IDs, and compact GIDs to ``1..N``."""

    doc: MapDocument
    plan: GidOptimizationPlan
    on_capture_state: Callable[[], None] | None = None
    on_remap_state: Callable[[dict[int, int], set[int]], None] | None = None
    on_restore_state: Callable[[], None] | None = None
    label: str = "Optimize GIDs"
    _captured: bool = field(default=False, init=False)
    _prev_tilesets: dict[int, TilesetEntryModel] = field(
        default_factory=dict, init=False
    )
    _prev_layers: dict[tuple[str, str], list[int]] = field(
        default_factory=dict, init=False
    )
    _prev_baked: dict[tuple[str, str], dict] = field(default_factory=dict, init=False)
    _prev_active_gid: int = field(default=0, init=False)

    def execute(self) -> None:
        if not self.plan.has_changes:
            return
        if not self._captured:
            self._captured = True
            self._prev_tilesets = {
                gid: entry.clone() for gid, entry in self.doc.tilesets.items()
            }
            self._prev_active_gid = self.doc.active_gid
            self._prev_layers.clear()
            self._prev_baked.clear()
            gid_map = self.plan.gid_map
            for key, chunk in self.doc.chunks.items():
                for layer_id, arr in chunk.layers.items():
                    if any(g != 0 and gid_map.get(g, g) != g for g in arr):
                        self._prev_layers[(key, layer_id)] = list(arr)
                        if layer_id in chunk.baked_physics:
                            self._prev_baked[(key, layer_id)] = copy.deepcopy(
                                chunk.baked_physics[layer_id]
                            )
            # Also clear baked physics if a merged duplicate changed physics.
            for gid in self.plan.merged_duplicates:
                for key, chunk in self.doc.chunks.items():
                    for layer_id, arr in chunk.layers.items():
                        if (
                            (key, layer_id) not in self._prev_baked
                            and layer_id in chunk.baked_physics
                            and gid in arr
                        ):
                            self._prev_baked[(key, layer_id)] = copy.deepcopy(
                                chunk.baked_physics[layer_id]
                            )
            if self.on_capture_state is not None:
                self.on_capture_state()

        gid_map = self.plan.gid_map
        removed_set = self.plan.removed_set
        self.doc.tilesets = {
            gid: entry.clone() for gid, entry in self.plan.new_tilesets.items()
        }
        for key, layer_id in self._prev_layers:
            chunk = self.doc.chunks.get(key)
            if chunk is None or layer_id not in chunk.layers:
                continue
            src = self._prev_layers[(key, layer_id)]
            chunk.layers[layer_id] = [gid_map.get(g, g) if g != 0 else 0 for g in src]
        for key, layer_id in self._prev_baked:
            chunk = self.doc.chunks.get(key)
            if chunk is not None:
                chunk.baked_physics.pop(layer_id, None)

        old_active = self._prev_active_gid
        if old_active in gid_map:
            self.doc.active_gid = gid_map[old_active]
        elif old_active in removed_set:
            self.doc.active_gid = 0

        if self.on_remap_state is not None:
            self.on_remap_state(gid_map, removed_set)

        self.doc.invalidate_caches()
        self.doc.mark_global_visual_dirty()
        self.doc.mark_dirty()

    def undo(self) -> None:
        if not self._captured:
            return
        self.doc.tilesets = {
            gid: entry.clone() for gid, entry in self._prev_tilesets.items()
        }
        for (key, layer_id), prev_arr in self._prev_layers.items():
            chunk = self.doc.chunks.get(key)
            if chunk is not None:
                chunk.layers[layer_id] = list(prev_arr)
        for (key, layer_id), prev_baked in self._prev_baked.items():
            chunk = self.doc.chunks.get(key)
            if chunk is not None:
                chunk.baked_physics[layer_id] = copy.deepcopy(prev_baked)
        self.doc.active_gid = self._prev_active_gid
        if self.on_restore_state is not None:
            self.on_restore_state()
        self.doc.invalidate_caches()
        self.doc.mark_global_visual_dirty()
        self.doc.mark_dirty()
