"""Project session and configuration persistence service.

Replaces the old ``scripts.app.context.Context``. Accepts an explicit
``global_config_path`` so unit tests never overwrite the checked-in
``data/settings.json``.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Final

import plyunit
from scripts.core import limits
from scripts.core.errors import ProjectError
from scripts.core.exclude import ExcludeRules, resolve_excludes
from scripts.core.models.asset_document import GridParams
from scripts.core.models.metadata import (
    AnimationMetadata,
    MetadataEnvelope,
    MetadataKind,
    metadata_file_path,
    resolve_target_key,
)
from scripts.core.models.project import EditorConfig, ProjectConfig
from scripts.core.models.settings import GlobalConfig
from scripts.core.models.ui import UIState
from scripts.core.models.workspace import WorkspaceState
from scripts.core.serialization.json_io import read_json_safe, write_json_atomic

__all__ = (
    "DEFAULT_GLOBAL_CONFIG_PATH",
    "ProjectError",
    "ProjectService",
)

logger = logging.getLogger(__name__)

_SETTINGS_FILENAME: Final[str] = "settings.json"


def _resolve_default_global_config_path() -> Path:
    """Return default settings.json path in dev mode or compiled executable dir."""
    if "__compiled__" in globals() or getattr(sys, "frozen", False):
        return Path(sys.argv[0]).resolve().parent / "data" / _SETTINGS_FILENAME
    return (
        Path(__file__).resolve().parent.parent.parent.parent
        / "data"
        / _SETTINGS_FILENAME
    )


DEFAULT_GLOBAL_CONFIG_PATH: Final[Path] = _resolve_default_global_config_path()


class ProjectService(plyunit.ServiceUnit):
    """Owns global/project config lifecycle, dirty flag, and session state."""

    def __init__(
        self,
        *,
        global_config_path: Path | None = None,
        workspace: WorkspaceState | None = None,
        ui: UIState | None = None,
    ) -> None:
        super().__init__("ProjectService", tags={"service", "project"})
        self._global_config_path: Path = (
            global_config_path
            if global_config_path is not None
            else DEFAULT_GLOBAL_CONFIG_PATH
        )
        self.project: ProjectConfig = ProjectConfig(name="")
        self.editor: EditorConfig = EditorConfig()
        self.global_: GlobalConfig = GlobalConfig()

        self.project_root: Path = Path("")
        self.project_active: bool = False
        self.project_created_at: bool = False
        self.excludes: ExcludeRules = ExcludeRules()
        self.dirty: bool = False

        self.workspace: WorkspaceState = (
            workspace if workspace is not None else WorkspaceState()
        )
        self.ui: UIState = ui if ui is not None else UIState()
        self._animation_metadata_cache: dict[str, AnimationMetadata] = {}

    @property
    def global_config_path(self) -> Path:
        return self._global_config_path

    @property
    def project_dir(self) -> Path:
        """Directory holding ``.ply-editor`` metadata for the open project."""
        return self.project_root / limits.PROJECT_DIR_NAME

    @property
    def metadata_dir(self) -> Path:
        """Directory holding domain-partitioned editor metadata JSON files."""
        return self.project_dir / limits.METADATA_DIR_NAME

    def load_metadata_envelope(
        self, kind: MetadataKind, target_rel: str
    ) -> MetadataEnvelope | None:
        """Read a metadata envelope from ``.ply-editor/metadata/<kind>/<target>``."""
        if not self.project_active:
            return None
        path = metadata_file_path(self.project_dir, kind, target_rel)
        if path is None:
            return None
        raw = read_json_safe(path)
        if raw is None:
            return None
        return MetadataEnvelope.from_dict(
            raw, expected_kind=kind, fallback_target=target_rel
        )

    def save_metadata_envelope(self, envelope: MetadataEnvelope) -> bool:
        """Persist a metadata envelope atomically under ``.ply-editor/metadata/``."""
        if not self.project_active:
            return False
        path = metadata_file_path(self.project_dir, envelope.kind, envelope.target)
        if path is None:
            logger.warning(
                "Refusing to write metadata outside %s: kind=%s target=%r",
                limits.METADATA_DIR_NAME,
                envelope.kind,
                envelope.target,
            )
            return False
        return write_json_atomic(path, envelope.to_dict())

    def _animation_meta_key(
        self, doc_path: Path | None, *, session_id: str
    ) -> tuple[str, str | None]:
        if doc_path is not None and self.project_active:
            rel = resolve_target_key(doc_path, self.project_root)
            if rel is not None:
                return rel, rel
        return f"__unsaved__:{session_id}", None

    def load_animation_metadata(
        self, doc_path: Path | None, *, session_id: str
    ) -> AnimationMetadata:
        """Return cached or persisted editor metadata for an animation file."""
        cache_key, target_rel = self._animation_meta_key(
            doc_path, session_id=session_id
        )
        cached = self._animation_metadata_cache.get(cache_key)
        if cached is not None:
            return cached

        meta = AnimationMetadata()
        if target_rel is not None:
            envelope = self.load_metadata_envelope("animation", target_rel)
            if envelope is not None:
                meta = AnimationMetadata.from_dict(envelope.data)
        self._animation_metadata_cache[cache_key] = meta
        return meta

    def get_animation_asset_grid(
        self, doc_path: Path | None, asset_id: str, *, session_id: str
    ) -> GridParams | None:
        """Return saved grid settings for ``asset_id`` in an animation file."""
        meta = self.load_animation_metadata(doc_path, session_id=session_id)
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
        cache_key, target_rel = self._animation_meta_key(
            doc_path, session_id=session_id
        )
        meta = self.load_animation_metadata(doc_path, session_id=session_id)
        meta.asset_grids[asset_id] = grid.with_updates(width=0, height=0)
        self._animation_metadata_cache[cache_key] = meta
        if target_rel is None or not self.project_active:
            return False
        envelope = MetadataEnvelope(
            kind="animation",
            target=target_rel,
            data=meta.to_dict(),
        )
        return self.save_metadata_envelope(envelope)

    def migrate_animation_metadata(
        self,
        old_path: Path | None,
        new_path: Path,
        *,
        session_id: str,
    ) -> bool:
        """Copy/move cached animation metadata when saved to a new path."""
        old_key, old_rel = self._animation_meta_key(old_path, session_id=session_id)
        new_key, new_rel = self._animation_meta_key(new_path, session_id=session_id)
        if old_key == new_key:
            return False

        source_meta = self._animation_metadata_cache.get(old_key)
        if source_meta is None and old_rel is not None:
            loaded = self.load_animation_metadata(old_path, session_id=session_id)
            if not loaded.is_empty:
                source_meta = loaded
        if source_meta is None or source_meta.is_empty:
            return False

        cloned = source_meta.clone()
        if old_rel is None:
            self._animation_metadata_cache.pop(old_key, None)
        self._animation_metadata_cache[new_key] = cloned
        if new_rel is None or not self.project_active:
            return False
        return self.save_metadata_envelope(
            MetadataEnvelope(kind="animation", target=new_rel, data=cloned.to_dict())
        )

    def mark_dirty(self) -> None:
        """Mark the project session as having unsaved edits."""
        self.dirty = True

    def clear_dirty(self) -> None:
        """Clear the project-level dirty flag."""
        self.dirty = False

    def set_project_root(self, root: Path) -> None:
        self.project_root = root

    def load_global_config(self, path: Path | None = None) -> GlobalConfig:
        """Load global editor config from disk; defaults when missing/corrupt."""
        target = path if path is not None else self._global_config_path
        result = read_json_safe(target)
        self.global_ = (
            GlobalConfig() if result is None else GlobalConfig.from_dict(result)
        )
        return self.global_

    def save_global_config(self, path: Path | None = None) -> bool:
        """Write global editor config atomically."""
        target = path if path is not None else self._global_config_path
        return write_json_atomic(target, self.global_.to_dict())

    def load_project_config(
        self, path: Path, *, fallback_name: str = ""
    ) -> ProjectConfig:
        raw = read_json_safe(path)
        fallback = fallback_name or (path.parent.name or str(path))
        self.project = (
            ProjectConfig(name=fallback)
            if raw is None
            else ProjectConfig.from_dict(raw, fallback_name=fallback)
        )
        return self.project

    def save_project_config(self) -> bool:
        return write_json_atomic(
            self.project_dir / limits.PROJECT_CONFIG_NAME, self.project.to_dict()
        )

    def load_editor_config(self, path: Path) -> EditorConfig:
        raw = read_json_safe(path)
        self.editor = EditorConfig() if raw is None else EditorConfig.from_dict(raw)
        return self.editor

    def save_editor_config(self) -> bool:
        return write_json_atomic(
            self.project_dir / limits.EDITOR_CONFIG_NAME, self.editor.to_dict()
        )

    def open_project(
        self,
        path: Path,
        *,
        initial_assets_root: str | None = None,
    ) -> bool:
        """Validate, scaffold, load configs, and activate ``path`` as the project."""
        root = Path(path).expanduser()
        try:
            root = root.resolve()
        except OSError as exc:
            raise ProjectError(f"Project path is unreadable: {path}") from exc

        if not root.exists():
            raise ProjectError(f"Project folder does not exist: {root}")
        if not root.is_dir():
            raise ProjectError(f"Project path is not a folder: {root}")

        last_root = self.project_root
        try:
            self.set_project_root(root)
            project_dir = self.project_dir
            created = not project_dir.is_dir()
            project_dir.mkdir(parents=True, exist_ok=True)

            self.load_project_config(
                project_dir / limits.PROJECT_CONFIG_NAME, fallback_name=root.name
            )
            self.load_editor_config(project_dir / limits.EDITOR_CONFIG_NAME)

            if created:
                if initial_assets_root is not None:
                    self.project.assets_root = initial_assets_root
                self.save_project_config()
                self.save_editor_config()
                logger.info("Project scaffold created at %s", project_dir)
        except OSError as exc:
            self.project_root = last_root
            raise ProjectError(
                f"Failed to prepare {limits.PROJECT_DIR_NAME}/ in {root}: {exc}"
            ) from exc

        if not self.project.name:
            self.project.name = root.name
            self.save_project_config()

        self.excludes = resolve_excludes(
            self.global_.exclude_folders or [],
            self.project.exclude_folders,
            override=self.project.exclude_override,
        )
        self.project_created_at = created
        self.project_active = True
        self.dirty = False
        self._animation_metadata_cache.clear()
        self.global_.touch_project(self.project_root, self.project.name)
        return created

    def close_project(self) -> None:
        """Save the open project and clear active session state."""
        if self.project_active:
            self.save()
        self.project_active = False
        self.project_created_at = False
        self.dirty = False
        self._animation_metadata_cache.clear()
        self.global_.last_project = None

    def save(self) -> None:
        """Sync active camera and persist global, project, and editor configs."""
        doc = self.workspace.active
        if doc is not None:
            self.editor.camera.x = doc.camera.x
            self.editor.camera.y = doc.camera.y
            self.editor.camera.zoom = doc.camera.zoom
            if doc.path:
                self.editor.last_open = str(doc.path)

        self.save_global_config()
        self.save_project_config()
        self.save_editor_config()
        self.dirty = False
        logger.info("Project save done in: %s", self.project_dir)
