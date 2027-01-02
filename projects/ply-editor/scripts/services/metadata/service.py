"""Single owner for editor metadata under ``.ply-editor/metadata/``."""

from __future__ import annotations

import copy
import logging
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Protocol, TypeVar

import plyunit
from scripts.core import limits
from scripts.core.models.asset_document import GridParams
from scripts.core.models.document import CameraState
from scripts.core.models.metadatas import (
    AnimationMetadata,
    AssetMetadata,
    GridToggles,
    MapMetadata,
    MetadataEnvelope,
    MetadataKind,
    clamp_thumb_size,
    metadata_file_path,
    resolve_target_key,
)
from scripts.core.models.metadatas.map import InspectorContext
from scripts.core.serialization.json_io import (
    delete_file_safe,
    read_json_safe,
    write_json_atomic,
)

if TYPE_CHECKING:
    from scripts.core.models.map_document import MapTool
    from scripts.services.project import ProjectService

__all__ = ("MetadataService",)

logger = logging.getLogger(__name__)


class _UnsetType:
    """Sentinel type distinguishing omitted arguments from explicit ``None``."""


_UNSET: Final[_UnsetType] = _UnsetType()


class _MetadataRecord(Protocol):
    @property
    def is_empty(self) -> bool: ...

    def clone(self) -> Any: ...

    def to_dict(self) -> dict[str, Any]: ...


_T = TypeVar("_T", bound=_MetadataRecord)


class MetadataService(plyunit.ServiceUnit):
    """Owns caching, atomic I/O, debounce flushing, migration, and cleanup."""

    def __init__(
        self,
        project: ProjectService,
        *,
        debounce_seconds: float = limits.METADATA_DEBOUNCE_SECONDS,
    ) -> None:
        super().__init__("MetadataService", tags={"service", "metadata"})
        self._project: ProjectService = project
        self._debounce_seconds: float = max(0.0, debounce_seconds)
        self._animation_cache: dict[str, AnimationMetadata] = {}
        self._map_cache: dict[str, MapMetadata] = {}
        self._asset_cache: dict[str, AssetMetadata] = {}
        self._dirty_deadlines: dict[tuple[MetadataKind, str], float] = {}

    @property
    def metadata_dir(self) -> Path:
        """Directory holding domain-partitioned editor metadata JSON files."""
        return self._project.project_dir / limits.METADATA_DIR_NAME

    @property
    def pending_flush_count(self) -> int:
        """Number of debounced metadata entries awaiting write."""
        return len(self._dirty_deadlines)

    def clear_caches(self) -> None:
        """Drop all cached metadata and pending debounced write deadlines."""
        self._animation_cache.clear()
        self._map_cache.clear()
        self._asset_cache.clear()
        self._dirty_deadlines.clear()

    def load_envelope(
        self, kind: MetadataKind, target_rel: str
    ) -> MetadataEnvelope | None:
        """Read a metadata envelope from ``.ply-editor/metadata/<kind>/<target>``."""
        if not self._project.project_active:
            return None
        path = metadata_file_path(self._project.project_dir, kind, target_rel)
        if path is None:
            return None
        raw = read_json_safe(path)
        if raw is None:
            return None
        return MetadataEnvelope.from_dict(
            raw, expected_kind=kind, fallback_target=target_rel
        )

    def save_envelope(self, envelope: MetadataEnvelope) -> bool:
        """Persist a metadata envelope atomically under ``.ply-editor/metadata/``."""
        if not self._project.project_active:
            return False
        path = metadata_file_path(
            self._project.project_dir, envelope.kind, envelope.target
        )
        if path is None:
            logger.warning(
                "Refusing to write metadata outside %s: kind=%s target=%r",
                limits.METADATA_DIR_NAME,
                envelope.kind,
                envelope.target,
            )
            return False
        return write_json_atomic(path, envelope.to_dict())

    def _cache_key(
        self, doc_path: Path | None, *, session_id: str
    ) -> tuple[str, str | None]:
        if doc_path is not None and self._project.project_active:
            rel = resolve_target_key(doc_path, self._project.project_root)
            if rel is not None:
                return rel, rel
        return f"__unsaved__:{session_id}", None

    def _cache_for_kind(self, kind: MetadataKind) -> dict[str, Any]:
        if kind == "animation":
            return self._animation_cache
        if kind == "map":
            return self._map_cache
        return self._asset_cache

    def _persist_cached(
        self,
        kind: MetadataKind,
        cache_key: str,
        target_rel: str | None,
        data: dict[str, Any],
        *,
        immediate: bool,
        delay: float | None = None,
    ) -> bool:
        if target_rel is None or not self._project.project_active:
            return False
        deadline_key = (kind, cache_key)
        if immediate:
            self._dirty_deadlines.pop(deadline_key, None)
            return self.save_envelope(
                MetadataEnvelope(kind=kind, target=target_rel, data=data)
            )
        wait = self._debounce_seconds if delay is None else max(0.0, delay)
        self._dirty_deadlines[deadline_key] = time.monotonic() + wait
        return False

    def schedule_save(
        self,
        kind: MetadataKind,
        doc_path: Path | None,
        *,
        session_id: str,
        delay: float | None = None,
    ) -> None:
        """Schedule a debounced disk write for a cached in-project document."""
        cache_key, target_rel = self._cache_key(doc_path, session_id=session_id)
        if target_rel is None or not self._project.project_active:
            return
        wait = self._debounce_seconds if delay is None else max(0.0, delay)
        self._dirty_deadlines[(kind, cache_key)] = time.monotonic() + wait

    def _flush_keys(self, keys: list[tuple[MetadataKind, str]]) -> int:
        if not self._project.project_active:
            for key in keys:
                self._dirty_deadlines.pop(key, None)
            return 0
        written = 0
        for kind, target_rel in keys:
            self._dirty_deadlines.pop((kind, target_rel), None)
            meta = self._cache_for_kind(kind).get(target_rel)
            if meta is None:
                continue
            envelope = MetadataEnvelope(
                kind=kind,
                target=target_rel,
                data=meta.to_dict(),
            )
            if self.save_envelope(envelope):
                written += 1
        return written

    def flush_due(self, *, now: float | None = None) -> int:
        """Write all debounced metadata entries whose deadline has elapsed."""
        if not self._dirty_deadlines:
            return 0
        current = time.monotonic() if now is None else now
        due = [
            key
            for key, deadline in self._dirty_deadlines.items()
            if deadline <= current
        ]
        if not due:
            return 0
        return self._flush_keys(due)

    def flush_all(self) -> int:
        """Write all pending debounced metadata entries immediately."""
        if not self._dirty_deadlines:
            return 0
        return self._flush_keys(list(self._dirty_deadlines))

    def _migrate_kind(
        self,
        kind: MetadataKind,
        cache: dict[str, _T],
        old_path: Path | None,
        new_path: Path,
        *,
        session_id: str,
        loader: Any,
    ) -> bool:
        old_key, old_rel = self._cache_key(old_path, session_id=session_id)
        new_key, new_rel = self._cache_key(new_path, session_id=session_id)
        if old_key == new_key:
            return False

        source_meta = cache.get(old_key)
        if source_meta is None and old_rel is not None:
            loaded = loader(old_path, session_id=session_id)
            if not loaded.is_empty:
                source_meta = loaded
        if source_meta is None or source_meta.is_empty:
            return False

        cloned: _T = source_meta.clone()
        if old_rel is None:
            cache.pop(old_key, None)
            self._dirty_deadlines.pop((kind, old_key), None)
        cache[new_key] = cloned
        self._dirty_deadlines.pop((kind, new_key), None)
        if new_rel is None or not self._project.project_active:
            return False
        return self.save_envelope(
            MetadataEnvelope(kind=kind, target=new_rel, data=cloned.to_dict())
        )

    def delete_metadata(
        self,
        kind: MetadataKind,
        doc_path: Path | None,
        *,
        session_id: str,
    ) -> bool:
        """Remove cached and on-disk metadata for ``doc_path``."""
        cache_key, target_rel = self._cache_key(doc_path, session_id=session_id)
        cache = self._cache_for_kind(kind)
        if target_rel is not None or session_id:
            cache.pop(cache_key, None)
            self._dirty_deadlines.pop((kind, cache_key), None)
        if target_rel is None or not self._project.project_active:
            return False
        path = metadata_file_path(self._project.project_dir, kind, target_rel)
        if path is None:
            return False
        return delete_file_safe(path)

    # ------------------------------------------------------------------
    # Animation metadata
    # ------------------------------------------------------------------

    def load_animation(
        self, doc_path: Path | None, *, session_id: str
    ) -> AnimationMetadata:
        """Return cached or persisted editor metadata for an animation file."""
        cache_key, target_rel = self._cache_key(doc_path, session_id=session_id)
        cached = self._animation_cache.get(cache_key)
        if cached is not None:
            return cached

        meta = AnimationMetadata()
        if target_rel is not None:
            envelope = self.load_envelope("animation", target_rel)
            if envelope is not None:
                meta = AnimationMetadata.from_dict(envelope.data)
        self._animation_cache[cache_key] = meta
        return meta

    def get_animation_asset_grid(
        self, doc_path: Path | None, asset_id: str, *, session_id: str
    ) -> GridParams | None:
        """Return saved grid settings for ``asset_id`` in an animation file."""
        meta = self.load_animation(doc_path, session_id=session_id)
        grid = meta.asset_grids.get(asset_id)
        return grid.with_updates(width=0, height=0) if grid is not None else None

    def set_animation_asset_grid(
        self,
        doc_path: Path | None,
        asset_id: str,
        grid: GridParams,
        *,
        session_id: str,
    ) -> bool:
        """Update and persist grid settings for ``asset_id`` without dirtying doc."""
        cache_key, target_rel = self._cache_key(doc_path, session_id=session_id)
        meta = self.load_animation(doc_path, session_id=session_id)
        meta.asset_grids[asset_id] = grid.with_updates(width=0, height=0)
        self._animation_cache[cache_key] = meta
        return self._persist_cached(
            "animation",
            cache_key,
            target_rel,
            meta.to_dict(),
            immediate=True,
        )

    def migrate_animation(
        self,
        old_path: Path | None,
        new_path: Path,
        *,
        session_id: str,
    ) -> bool:
        """Copy/move cached animation metadata when saved to a new path."""
        return self._migrate_kind(
            "animation",
            self._animation_cache,
            old_path,
            new_path,
            session_id=session_id,
            loader=self.load_animation,
        )

    # ------------------------------------------------------------------
    # Map metadata
    # ------------------------------------------------------------------

    def load_map(self, doc_path: Path | None, *, session_id: str) -> MapMetadata:
        """Return cached or persisted editor metadata for a tilemap file."""
        cache_key, target_rel = self._cache_key(doc_path, session_id=session_id)
        cached = self._map_cache.get(cache_key)
        if cached is not None:
            return cached

        meta = MapMetadata()
        if target_rel is not None:
            envelope = self.load_envelope("map", target_rel)
            if envelope is not None:
                meta = MapMetadata.from_dict(envelope.data)
        self._map_cache[cache_key] = meta
        return meta

    def save_map(
        self,
        doc_path: Path | None,
        meta: MapMetadata,
        *,
        session_id: str,
        immediate: bool = True,
    ) -> bool:
        """Replace cached map metadata and persist immediately or debounced."""
        cache_key, target_rel = self._cache_key(doc_path, session_id=session_id)
        cloned = meta.clone()
        self._map_cache[cache_key] = cloned
        return self._persist_cached(
            "map",
            cache_key,
            target_rel,
            cloned.to_dict(),
            immediate=immediate,
        )

    def update_map_camera(
        self,
        doc_path: Path | None,
        camera: CameraState,
        *,
        session_id: str,
        immediate: bool = False,
    ) -> bool:
        """Update map camera state (debounced by default during pan/zoom)."""
        cache_key, target_rel = self._cache_key(doc_path, session_id=session_id)
        meta = self.load_map(doc_path, session_id=session_id)
        next_cam = CameraState(x=camera.x, y=camera.y, zoom=camera.zoom)
        if meta.camera == next_cam and (
            not immediate or ("map", cache_key) not in self._dirty_deadlines
        ):
            return False
        meta.camera = next_cam
        self._map_cache[cache_key] = meta
        return self._persist_cached(
            "map",
            cache_key,
            target_rel,
            meta.to_dict(),
            immediate=immediate,
        )

    def update_map_state(
        self,
        doc_path: Path | None,
        *,
        session_id: str,
        grid: GridToggles | _UnsetType = _UNSET,
        active_layer: str | _UnsetType = _UNSET,
        active_tool: MapTool | _UnsetType = _UNSET,
        snap_enabled: bool | _UnsetType = _UNSET,
        physics_snap_px: int | _UnsetType = _UNSET,
        selected_tileset_gid: int | _UnsetType = _UNSET,
        inspector_context: InspectorContext | _UnsetType = _UNSET,
        layer_ui: dict[str, dict[str, Any]] | _UnsetType = _UNSET,
        map_assets_visible: bool | _UnsetType = _UNSET,
        map_assets_thumb_size: float | _UnsetType = _UNSET,
        immediate: bool = True,
    ) -> bool:
        """Update explicit discrete map metadata fields and persist."""
        cache_key, target_rel = self._cache_key(doc_path, session_id=session_id)
        meta = self.load_map(doc_path, session_id=session_id)
        changed = False

        if not isinstance(grid, _UnsetType):
            next_grid = grid.clone()
            if meta.grid != next_grid:
                meta.grid = next_grid
                changed = True
        if not isinstance(active_layer, _UnsetType) and (
            meta.active_layer != active_layer
        ):
            meta.active_layer = active_layer
            changed = True
        if not isinstance(active_tool, _UnsetType) and meta.active_tool != active_tool:
            meta.active_tool = active_tool
            changed = True
        if not isinstance(snap_enabled, _UnsetType) and (
            meta.snap_enabled != snap_enabled
        ):
            meta.snap_enabled = snap_enabled
            changed = True
        if not isinstance(physics_snap_px, _UnsetType):
            clamped_snap = max(0, physics_snap_px)
            if meta.physics_snap_px != clamped_snap:
                meta.physics_snap_px = clamped_snap
                changed = True
        if not isinstance(selected_tileset_gid, _UnsetType):
            clamped_gid = max(0, selected_tileset_gid)
            if meta.selected_tileset_gid != clamped_gid:
                meta.selected_tileset_gid = clamped_gid
                changed = True
        if not isinstance(inspector_context, _UnsetType) and (
            meta.inspector_context != inspector_context
        ):
            meta.inspector_context = inspector_context
            changed = True
        if not isinstance(layer_ui, _UnsetType):
            next_layer_ui = copy.deepcopy(layer_ui)
            if meta.layer_ui != next_layer_ui:
                meta.layer_ui = next_layer_ui
                changed = True
        if not isinstance(map_assets_visible, _UnsetType) and (
            meta.map_assets_visible != map_assets_visible
        ):
            meta.map_assets_visible = map_assets_visible
            changed = True
        if not isinstance(map_assets_thumb_size, _UnsetType):
            clamped_thumb = clamp_thumb_size(map_assets_thumb_size)
            if meta.map_assets_thumb_size != clamped_thumb:
                meta.map_assets_thumb_size = clamped_thumb
                changed = True

        self._map_cache[cache_key] = meta
        if not changed and not (
            immediate and ("map", cache_key) in self._dirty_deadlines
        ):
            return False
        return self._persist_cached(
            "map",
            cache_key,
            target_rel,
            meta.to_dict(),
            immediate=immediate,
        )

    def migrate_map(
        self,
        old_path: Path | None,
        new_path: Path,
        *,
        session_id: str,
    ) -> bool:
        """Copy/move cached map metadata when saved to a new path."""
        return self._migrate_kind(
            "map",
            self._map_cache,
            old_path,
            new_path,
            session_id=session_id,
            loader=self.load_map,
        )

    def delete_map(self, doc_path: Path | None, *, session_id: str = "") -> bool:
        """Delete cached and persisted metadata for a deleted map file."""
        return self.delete_metadata("map", doc_path, session_id=session_id)

    # ------------------------------------------------------------------
    # Asset metadata
    # ------------------------------------------------------------------

    def load_asset(self, doc_path: Path | None, *, session_id: str) -> AssetMetadata:
        """Return cached or persisted editor metadata for an image asset."""
        cache_key, target_rel = self._cache_key(doc_path, session_id=session_id)
        cached = self._asset_cache.get(cache_key)
        if cached is not None:
            return cached

        meta = AssetMetadata()
        if target_rel is not None:
            envelope = self.load_envelope("asset", target_rel)
            if envelope is not None:
                meta = AssetMetadata.from_dict(envelope.data)
        self._asset_cache[cache_key] = meta
        return meta

    def save_asset(
        self,
        doc_path: Path | None,
        meta: AssetMetadata,
        *,
        session_id: str,
        immediate: bool = True,
    ) -> bool:
        """Replace cached asset metadata and persist immediately or debounced."""
        cache_key, target_rel = self._cache_key(doc_path, session_id=session_id)
        cloned = meta.clone()
        self._asset_cache[cache_key] = cloned
        return self._persist_cached(
            "asset",
            cache_key,
            target_rel,
            cloned.to_dict(),
            immediate=immediate,
        )

    def update_asset_camera(
        self,
        doc_path: Path | None,
        camera: CameraState,
        *,
        session_id: str,
        immediate: bool = False,
    ) -> bool:
        """Update asset camera state (debounced by default during pan/zoom)."""
        cache_key, target_rel = self._cache_key(doc_path, session_id=session_id)
        meta = self.load_asset(doc_path, session_id=session_id)
        next_cam = CameraState(x=camera.x, y=camera.y, zoom=camera.zoom)
        if meta.camera == next_cam and (
            not immediate or ("asset", cache_key) not in self._dirty_deadlines
        ):
            return False
        meta.camera = next_cam
        self._asset_cache[cache_key] = meta
        return self._persist_cached(
            "asset",
            cache_key,
            target_rel,
            meta.to_dict(),
            immediate=immediate,
        )

    def update_asset_state(
        self,
        doc_path: Path | None,
        *,
        session_id: str,
        grid: GridParams | _UnsetType | None = _UNSET,
        show_grid: bool | _UnsetType = _UNSET,
        show_region_labels: bool | _UnsetType = _UNSET,
        selected_region_name: str | _UnsetType | None = _UNSET,
        immediate: bool = True,
    ) -> bool:
        """Update explicit discrete asset metadata fields and persist."""
        cache_key, target_rel = self._cache_key(doc_path, session_id=session_id)
        meta = self.load_asset(doc_path, session_id=session_id)
        changed = False

        if not isinstance(grid, _UnsetType):
            next_grid = (
                grid.with_updates(width=0, height=0) if grid is not None else None
            )
            if meta.grid != next_grid:
                meta.grid = next_grid
                changed = True
        if not isinstance(show_grid, _UnsetType) and meta.show_grid != show_grid:
            meta.show_grid = show_grid
            changed = True
        if not isinstance(show_region_labels, _UnsetType) and (
            meta.show_region_labels != show_region_labels
        ):
            meta.show_region_labels = show_region_labels
            changed = True
        if not isinstance(selected_region_name, _UnsetType):
            normalized = (
                selected_region_name.strip()
                if selected_region_name is not None and selected_region_name.strip()
                else None
            )
            if meta.selected_region_name != normalized:
                meta.selected_region_name = normalized
                changed = True

        self._asset_cache[cache_key] = meta
        if not changed and not (
            immediate and ("asset", cache_key) in self._dirty_deadlines
        ):
            return False
        return self._persist_cached(
            "asset",
            cache_key,
            target_rel,
            meta.to_dict(),
            immediate=immediate,
        )

    def migrate_asset(
        self,
        old_path: Path | None,
        new_path: Path,
        *,
        session_id: str,
    ) -> bool:
        """Copy/move cached asset metadata when saved to a new path."""
        return self._migrate_kind(
            "asset",
            self._asset_cache,
            old_path,
            new_path,
            session_id=session_id,
            loader=self.load_asset,
        )

    def delete_asset(self, doc_path: Path | None, *, session_id: str = "") -> bool:
        """Delete cached and persisted metadata for a deleted asset file."""
        return self.delete_metadata("asset", doc_path, session_id=session_id)
