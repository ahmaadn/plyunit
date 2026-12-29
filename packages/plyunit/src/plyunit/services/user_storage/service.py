"""``UserStorage``: OS-level writable storage service separate from read-only VFS."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from plyunit.core.units.service_unit import ServiceUnit

from ._atomic import write_bytes_file
from ._paths import StorageArea, resolve_area_root, validate_segment
from .exceptions import PathTraversalError

__all__ = ("UserStorage",)


def _is_windows_drive_or_unc(raw: str) -> bool:
    if len(raw) >= 2 and raw[0].isalpha() and raw[1] == ":":
        return True
    return raw.startswith("\\\\") or raw.startswith("//")


class UserStorage(ServiceUnit):
    """Writable OS storage with path-traversal guards and atomic writes."""

    def __init__(
        self,
        *,
        app_name: str,
        org_name: str | None = None,
        base_dir: Path | None = None,
        tags: set[str] | None = None,
    ) -> None:
        app_seg = validate_segment(app_name, "app_name")
        org_seg = (
            validate_segment(org_name, "org_name") if org_name is not None else None
        )
        super().__init__(
            name="UserStorage",
            tags={"service", "user_storage", "storage"} | (tags or set()),
        )
        self.app_name: str = app_seg
        self.org_name: str | None = org_seg
        self._base_dir: Path | None = Path(base_dir) if base_dir is not None else None
        self._roots: dict[StorageArea, Path] = {}

    def root(self, area: StorageArea = "data") -> Path:
        """Return the resolved OS root path for ``area``."""
        cached = self._roots.get(area)
        if cached is not None:
            return cached
        resolved = resolve_area_root(
            app_name=self.app_name,
            org_name=self.org_name,
            base_dir=self._base_dir,
            area=area,
        )
        self._roots[area] = resolved
        return resolved

    def resolve(
        self, relative_path: str | Path, /, *, area: StorageArea = "data"
    ) -> Path:
        """Resolve ``relative_path`` safely inside ``root(area)``."""
        raw = str(relative_path)
        if "\x00" in raw:
            raise PathTraversalError("storage path must not contain NUL bytes")
        if _is_windows_drive_or_unc(raw):
            raise PathTraversalError(f"absolute or UNC path rejected: {raw!r}")
        rel = Path(relative_path)
        if rel.is_absolute():
            raise PathTraversalError(f"absolute path rejected: {raw!r}")

        root_dir = self.root(area)
        candidate = (root_dir / rel).resolve()
        try:
            candidate.relative_to(root_dir)
        except ValueError as exc:
            raise PathTraversalError(
                f"path {raw!r} escapes UserStorage root {str(root_dir)!r}"
            ) from exc
        if os.path.isabs(raw) or raw.startswith(("/", "\\")):
            raise PathTraversalError(f"absolute path rejected: {raw!r}")
        return candidate

    def ensure_dir(
        self, relative_path: str | Path = "", /, *, area: StorageArea = "data"
    ) -> Path:
        target = self.resolve(relative_path, area=area)
        target.mkdir(parents=True, exist_ok=True)
        return target

    def exists(
        self, relative_path: str | Path, /, *, area: StorageArea = "data"
    ) -> bool:
        return self.resolve(relative_path, area=area).exists()

    def is_file(
        self, relative_path: str | Path, /, *, area: StorageArea = "data"
    ) -> bool:
        return self.resolve(relative_path, area=area).is_file()

    def list_dir(
        self, relative_path: str | Path = "", /, *, area: StorageArea = "data"
    ) -> list[str]:
        target = self.resolve(relative_path, area=area)
        if not target.exists():
            return []
        return sorted(entry.name for entry in target.iterdir())

    def delete(
        self, relative_path: str | Path, /, *, area: StorageArea = "data"
    ) -> bool:
        target = self.resolve(relative_path, area=area)
        if not target.exists() and not target.is_symlink():
            return False
        if target.is_dir() and not target.is_symlink():
            if any(target.iterdir()):
                raise IsADirectoryError(
                    f"refusing to delete non-empty directory {str(target)!r}"
                )
            target.rmdir()
            return True
        target.unlink()
        return True

    def read_bytes(
        self, relative_path: str | Path, /, *, area: StorageArea = "data"
    ) -> bytes:
        return self.resolve(relative_path, area=area).read_bytes()

    def write_bytes(
        self,
        relative_path: str | Path,
        data: bytes,
        /,
        *,
        area: StorageArea = "data",
        atomic: bool = True,
    ) -> Path:
        target = self.resolve(relative_path, area=area)
        return write_bytes_file(target, data, atomic=atomic)

    def read_text(
        self,
        relative_path: str | Path,
        /,
        *,
        encoding: str = "utf-8",
        area: StorageArea = "data",
    ) -> str:
        return self.resolve(relative_path, area=area).read_text(encoding=encoding)

    def write_text(
        self,
        relative_path: str | Path,
        text: str,
        /,
        *,
        encoding: str = "utf-8",
        area: StorageArea = "data",
        atomic: bool = True,
    ) -> Path:
        target = self.resolve(relative_path, area=area)
        return write_bytes_file(target, text.encode(encoding), atomic=atomic)

    def read_json(
        self, relative_path: str | Path, /, *, area: StorageArea = "data"
    ) -> Any:
        return json.loads(self.read_text(relative_path, encoding="utf-8", area=area))

    def write_json(
        self,
        relative_path: str | Path,
        payload: Any,
        /,
        *,
        indent: int | None = 2,
        area: StorageArea = "data",
        atomic: bool = True,
    ) -> Path:
        encoded = json.dumps(payload, indent=indent)
        return self.write_text(
            relative_path, encoded, encoding="utf-8", area=area, atomic=atomic
        )
