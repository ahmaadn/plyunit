"""Workspace, project, and plyunit-build.json discovery helpers."""

from __future__ import annotations

import fnmatch
import json
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

BUILD_CONFIG_NAME = "plyunit-build.json"
type ProjectMode = Literal["workspace", "standalone", "isolated"]


class CliError(Exception):
    """User-facing CLI error."""


@dataclass(frozen=True, slots=True)
class ProjectInfo:
    """Resolved metadata for a plyunit project."""

    name: str
    path: Path
    entry: str
    mode: ProjectMode
    has_venv: bool
    repo_root: Path


def _is_repo_root(candidate: Path) -> bool:
    pyproject = candidate / "pyproject.toml"
    if not (candidate / "packages").is_dir() or not pyproject.is_file():
        return False
    try:
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return False
    uv_table = data.get("tool", {}).get("uv", {})
    return isinstance(uv_table, dict) and "workspace" in uv_table


def find_repo_root(start: Path | None = None) -> Path:
    """Locate the plyunit monorepo root.

    Resolution order:
    1. ``PLYUNIT_ROOT`` environment variable (if set).
    2. Parent directories of this editable package's location.
    3. Parent directories of ``start`` (defaults to ``Path.cwd()``).
    """
    env_root = os.environ.get("PLYUNIT_ROOT")
    if env_root:
        candidate = Path(env_root).expanduser().resolve()
        if not _is_repo_root(candidate):
            raise CliError(
                f"PLYUNIT_ROOT does not point to a plyunit monorepo root: {candidate}"
            )
        return candidate

    module_path = Path(__file__).resolve()
    for parent in module_path.parents:
        if _is_repo_root(parent):
            return parent

    cwd = (start or Path.cwd()).resolve()
    for parent in (cwd, *cwd.parents):
        if _is_repo_root(parent):
            return parent

    raise CliError(
        "Could not locate the plyunit monorepo root. "
        "Set PLYUNIT_ROOT or install via: "
        "uv tool install --editable packages/plyunit-cli"
    )


def load_workspace_members(repo_root: Path) -> tuple[str, ...]:
    """Read [tool.uv.workspace].members patterns from the root pyproject.toml."""
    pyproject = repo_root / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    members = data.get("tool", {}).get("uv", {}).get("workspace", {}).get("members", [])
    if not isinstance(members, list):
        return ()
    return tuple(str(m) for m in members)


def is_workspace_member(project_dir: Path, repo_root: Path) -> bool:
    """Return True if project_dir matches root [tool.uv.workspace].members."""
    resolved = project_dir.resolve()
    try:
        rel = resolved.relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return False
    for pattern in load_workspace_members(repo_root):
        if fnmatch.fnmatch(rel, pattern):
            return True
    return False


def read_entry_from_build_config(project_dir: Path) -> str:
    """Read and validate the 'entry' field from plyunit-build.json."""
    config_path = project_dir / BUILD_CONFIG_NAME
    if not config_path.is_file():
        raise CliError(f"Missing {BUILD_CONFIG_NAME} in {project_dir}")
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CliError(f"Failed to read {config_path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise CliError(f"{config_path} must contain a JSON object")

    entry = raw.get("entry", "main.py")
    if not isinstance(entry, str) or not entry.endswith(".py"):
        raise CliError(f"Invalid 'entry' in {config_path}: {entry!r}")

    entry_path = (project_dir / entry).resolve()
    if not entry_path.is_relative_to(project_dir.resolve()):
        raise CliError(f"'entry' escapes project directory in {config_path}: {entry!r}")
    if not entry_path.is_file():
        raise CliError(f"Entry file not found: {entry_path}")
    return entry


def build_project_info(project_dir: Path, repo_root: Path) -> ProjectInfo:
    """Construct ProjectInfo for a directory containing plyunit-build.json."""
    resolved = project_dir.resolve()
    entry = read_entry_from_build_config(resolved)
    if is_workspace_member(resolved, repo_root):
        mode: ProjectMode = "workspace"
        has_venv = (repo_root / ".venv").is_dir()
    elif (resolved / "scripts" / "plyunit").is_dir():
        mode = "isolated"
        has_venv = (resolved / ".venv").is_dir()
    else:
        mode = "standalone"
        has_venv = (resolved / ".venv").is_dir()
    return ProjectInfo(
        name=resolved.name,
        path=resolved,
        entry=entry,
        mode=mode,
        has_venv=has_venv,
        repo_root=repo_root,
    )


def resolve_project(
    target: str | None,
    repo_root: Path,
    /,
    *,
    cwd: Path | None = None,
) -> ProjectInfo:
    """Resolve a project from an explicit name/path or from the current directory."""
    current = (cwd or Path.cwd()).resolve()
    if target is None:
        if not (current / BUILD_CONFIG_NAME).is_file():
            raise CliError(
                f"No {BUILD_CONFIG_NAME} found in {current}. "
                "Pass a project name or path, or run from inside a project folder."
            )
        return build_project_info(current, repo_root)

    candidate = Path(target)
    if not candidate.is_absolute():
        rel_candidate = (current / candidate).resolve()
        if (rel_candidate / BUILD_CONFIG_NAME).is_file():
            return build_project_info(rel_candidate, repo_root)
    elif (candidate / BUILD_CONFIG_NAME).is_file():
        return build_project_info(candidate, repo_root)

    by_name = (repo_root / "projects" / target).resolve()
    if (by_name / BUILD_CONFIG_NAME).is_file():
        return build_project_info(by_name, repo_root)

    raise CliError(
        f"Project '{target}' not found (checked {candidate} and {by_name} "
        f"for {BUILD_CONFIG_NAME})."
    )


def list_projects(repo_root: Path) -> list[ProjectInfo]:
    """List all projects under <repo_root>/projects/ containing plyunit-build.json."""
    projects_dir = repo_root / "projects"
    if not projects_dir.is_dir():
        return []
    found: list[ProjectInfo] = []
    for child in sorted(projects_dir.iterdir()):
        if child.is_dir() and (child / BUILD_CONFIG_NAME).is_file():
            found.append(build_project_info(child, repo_root))
    return found


def venv_executable(env_root: Path, name: str) -> Path:
    """Return the path to a console script inside a uv virtual environment."""
    scripts_dir = env_root / ".venv" / ("Scripts" if os.name == "nt" else "bin")
    if os.name == "nt":
        return scripts_dir / f"{name}.exe"
    return scripts_dir / name
