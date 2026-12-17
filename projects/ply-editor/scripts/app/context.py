from __future__ import annotations

import logging
from pathlib import Path
from typing import Final

import plyunit
from scripts import constants as const
from scripts.core.exclude import ExcludeRules, resolve_excludes
from scripts.services.json_io import read_json_safe, write_json_atomic
from scripts.state.project import EditorConfig, ProjectConfig
from scripts.state.settings import GlobalConfig
from scripts.state.ui import UIState
from scripts.state.workspace import WorkspaceState

__all__ = ("GLOBAL_CONFIG_DIR", "GLOBAL_CONFIG_PATH", "Context", "ProjectError")


logger = logging.getLogger(__name__)

SETTINGS_FILENAME: Final = "settings.json"
GLOBAL_CONFIG_DIR: Final = Path(__file__).parent.parent.parent / "data"
GLOBAL_CONFIG_PATH: Final = GLOBAL_CONFIG_DIR / SETTINGS_FILENAME


class ProjectError(RuntimeError):
    """Failure while opening or preparing a project."""


class Context(plyunit.ServiceUnit):
    """Own global/project config lifecycle and shared editor session state."""

    def __init__(self) -> None:
        super().__init__("Context", tags={"service", "context"})
        self.project: ProjectConfig = ProjectConfig(name="")
        self.editor: EditorConfig = EditorConfig()
        self.global_: GlobalConfig = GlobalConfig()

        # Project
        self.project_root: Path = Path("")
        self.project_active: bool = False
        self.project_created_at: bool = False
        self.excludes: ExcludeRules = ExcludeRules()
        self.scan_result = None

        # Workspace & UI state
        self.workspace: WorkspaceState = WorkspaceState()
        self.ui: UIState = UIState()

    @property
    def project_dir(self) -> Path:
        """Directory holding ``.ply-editor`` metadata for the open project."""
        return self.project_root / const.PROJECT_DIR_NAME

    def set_project_root(self, root: Path) -> None:
        """Set the project root."""
        self.project_root = root

    def load_global_config(self, path: Path | None = None) -> GlobalConfig:
        """Load the global config from disk; defaults when missing/corrupt."""
        p = path or GLOBAL_CONFIG_PATH
        result = read_json_safe(p)
        if result is None:
            self.global_ = GlobalConfig()
        else:
            self.global_ = GlobalConfig.from_dict(result)
        return self.global_

    def save_global_config(self, path: Path | None = None) -> bool:
        """Write the global config atomically."""
        p = path or GLOBAL_CONFIG_PATH
        return write_json_atomic(p, self.global_.to_dict())

    def load_project_config(
        self, path: Path, *, fallback_name: str = ""
    ) -> ProjectConfig:
        """Load ``project.json``; defaults when missing or corrupt."""
        raw = read_json_safe(path)
        fallback = fallback_name or (path.parent.name or str(path))
        if raw is None:
            self.project = ProjectConfig(name=fallback)
        else:
            self.project = ProjectConfig.from_dict(raw, fallback_name=fallback)
        return self.project

    def save_project_config(self) -> bool:
        """Write ``project.json`` atomically."""
        return write_json_atomic(
            self.project_dir / const.PROJECT_CONFIG_NAME, self.project.to_dict()
        )

    def load_editor_config(self, path: Path) -> EditorConfig:
        """Load ``editor.json``; defaults when missing or corrupt."""
        raw = read_json_safe(path)
        if raw is None:
            self.editor = EditorConfig()
        else:
            self.editor = EditorConfig.from_dict(raw)
        return self.editor

    def save_editor_config(self) -> bool:
        """Write ``editor.json`` atomically."""
        return write_json_atomic(
            self.project_dir / const.EDITOR_CONFIG_NAME, self.editor.to_dict()
        )

    def open_project(self, path: Path) -> bool:
        """Validate, scaffold, load configs, and activate ``path`` as the project.

        Returns:
            ``True`` when a fresh ``.ply-editor`` directory was created.

        Raises:
            ProjectError: When ``path`` cannot be resolved or is not a folder.
        """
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
                project_dir / const.PROJECT_CONFIG_NAME, fallback_name=root.name
            )
            self.load_editor_config(project_dir / const.EDITOR_CONFIG_NAME)

            if created:
                self.save_project_config()
                self.save_editor_config()
                logger.info("Scaffold project dibuat di %s", project_dir)
        except OSError as exc:
            self.project_root = last_root
            raise ProjectError(
                f"Failed to prepare {const.PROJECT_DIR_NAME}/ in {root}: {exc}"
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
        self.global_.touch_project(self.project_root, self.project.name)
        return created

    def close_project(self) -> None:
        """Save the open project and clear active session state."""
        if self.project_active:
            self.save()
        self.project_active = False
        self.project_created_at = False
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
        logger.info("Project save done in : %s", self.project_dir)
