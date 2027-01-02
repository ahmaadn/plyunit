"""VFS backends: FolderVFS (dev mode) and PakVFS (built .exe mode)."""

from __future__ import annotations

import json
from pathlib import Path, PurePosixPath
from typing import Protocol, runtime_checkable

from plyunit_vfs._format import DEFAULT_MAX_ENTRY_BYTES, normalize_vfs_path
from plyunit_vfs._pak_reader import PakReader
from plyunit_vfs.exceptions import AssetNotFoundError, PathTraversalError


def _normalize_glob_pattern(pattern: str) -> str:
    """Validate and normalize a relative POSIX glob pattern."""
    if "\x00" in pattern:
        raise PathTraversalError(f"Null byte in glob pattern: {pattern!r}")
    raw = pattern.replace("\\", "/")
    if raw.startswith("/") or (len(raw) >= 2 and raw[1] == ":"):
        raise PathTraversalError(f"Absolute glob pattern forbidden: {pattern!r}")
    parts: list[str] = []
    for part in raw.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise PathTraversalError(
                f"Path traversal forbidden in glob pattern: {pattern!r}"
            )
        parts.append(part)
    if not parts:
        raise PathTraversalError(f"Empty glob pattern forbidden: {pattern!r}")
    return "/".join(parts)


@runtime_checkable
class VFSBackend(Protocol):
    """Minimal contract shared by FolderVFS and PakVFS."""

    def read_bytes(self, path: str) -> bytes: ...
    def read_text(self, path: str, /, *, encoding: str = "utf-8") -> str: ...
    def read_json(self, path: str) -> dict: ...
    def exists(self, path: str) -> bool: ...
    def is_file(self, path: str) -> bool: ...
    def is_dir(self, path: str) -> bool: ...
    def list_dir(self, path: str = "") -> list[str]: ...
    def glob(self, directory: str, pattern: str) -> list[str]: ...
    def resolve_path(self, path: str) -> Path | None: ...
    def content_hash(self, path: str) -> bytes | None: ...
    def close(self) -> None: ...


class FolderVFS:
    """Filesystem-backed VFS restricted strictly inside ``base_dir``."""

    def __init__(self, base_dir: Path | str) -> None:
        self.base_dir = Path(base_dir).resolve()

    def _safe_path(self, path: str, /, *, allow_empty: bool = False) -> Path:
        norm = normalize_vfs_path(path, allow_empty=allow_empty)
        candidate = (self.base_dir / norm).resolve() if norm else self.base_dir
        if not candidate.is_relative_to(self.base_dir):
            raise PathTraversalError(f"Path escapes base directory: {path!r}")
        return candidate

    def read_bytes(self, path: str) -> bytes:
        target = self._safe_path(path)
        if not target.is_file():
            raise AssetNotFoundError(f"Asset not found: {path}")
        return target.read_bytes()

    def read_text(self, path: str, /, *, encoding: str = "utf-8") -> str:
        return self.read_bytes(path).decode(encoding)

    def read_json(self, path: str) -> dict:
        return json.loads(self.read_text(path))

    def exists(self, path: str) -> bool:
        try:
            return self._safe_path(path, allow_empty=True).exists()
        except PathTraversalError:
            return False

    def is_file(self, path: str) -> bool:
        try:
            return self._safe_path(path).is_file()
        except PathTraversalError:
            return False

    def is_dir(self, path: str) -> bool:
        try:
            return self._safe_path(path, allow_empty=True).is_dir()
        except PathTraversalError:
            return False

    def list_dir(self, path: str = "") -> list[str]:
        target = self._safe_path(path, allow_empty=True)
        if not target.is_dir():
            return []
        prefix = normalize_vfs_path(path, allow_empty=True)
        items = [p.name for p in sorted(target.iterdir())]
        return [f"{prefix}/{n}" if prefix else n for n in items]

    def glob(self, directory: str, pattern: str) -> list[str]:
        target = self._safe_path(directory, allow_empty=True)
        norm_pattern = _normalize_glob_pattern(pattern)
        if not target.is_dir():
            return []
        matches: list[str] = []
        for p in target.glob(norm_pattern):
            resolved = p.resolve()
            if not resolved.is_relative_to(self.base_dir):
                raise PathTraversalError(f"Glob match escapes base directory: {p!r}")
            if resolved.is_file():
                matches.append(p.relative_to(self.base_dir).as_posix())
        return sorted(matches)

    def resolve_path(self, path: str) -> Path | None:
        return self._safe_path(path, allow_empty=True)

    def content_hash(self, path: str) -> bytes | None:
        return None

    def close(self) -> None:
        return None

    def __enter__(self) -> FolderVFS:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class PakVFS:
    """Archive-backed VFS serving O(1) reads from a PLYP .pak file."""

    def __init__(
        self,
        pak_path: Path | str,
        /,
        *,
        key: bytes | None = None,
        verify_crc: bool = True,
        verify_toc_hash: bool = True,
        max_entry_bytes: int = DEFAULT_MAX_ENTRY_BYTES,
    ) -> None:
        self._reader = PakReader(
            pak_path,
            key=key,
            verify_crc=verify_crc,
            verify_toc_hash=verify_toc_hash,
            max_entry_bytes=max_entry_bytes,
        )
        dirs: set[str] = set()
        for entry_path in self._reader.entries:
            parent = entry_path.rsplit("/", 1)
            while len(parent) == 2:
                dirs.add(parent[0])
                parent = parent[0].rsplit("/", 1)
        self._dirs = frozenset(dirs)

    def read_bytes(self, path: str) -> bytes:
        return self._reader.read_entry(path)

    def read_text(self, path: str, /, *, encoding: str = "utf-8") -> str:
        return self.read_bytes(path).decode(encoding)

    def read_json(self, path: str) -> dict:
        return json.loads(self.read_text(path))

    def exists(self, path: str) -> bool:
        return self.is_file(path) or self.is_dir(path)

    def is_file(self, path: str) -> bool:
        return path in self._reader

    def is_dir(self, path: str) -> bool:
        try:
            norm = normalize_vfs_path(path, allow_empty=True)
        except PathTraversalError:
            return False
        return norm == "" or norm in self._dirs

    def list_dir(self, path: str = "") -> list[str]:
        norm = normalize_vfs_path(path, allow_empty=True)
        prefix = f"{norm}/" if norm else ""
        children: set[str] = set()
        for entry_path in self._reader.entries:
            if not entry_path.startswith(prefix):
                continue
            rest = entry_path[len(prefix) :]
            name = rest.split("/", 1)[0]
            children.add(f"{prefix}{name}")
        return sorted(children)

    def glob(self, directory: str, pattern: str) -> list[str]:
        norm = normalize_vfs_path(directory, allow_empty=True)
        norm_pattern = _normalize_glob_pattern(pattern)
        prefix = f"{norm}/" if norm else ""
        matches: list[str] = []
        for entry_path in self._reader.entries:
            if not entry_path.startswith(prefix):
                continue
            rel = entry_path[len(prefix) :]
            if PurePosixPath(rel).full_match(norm_pattern):
                matches.append(entry_path)
        return sorted(matches)

    def resolve_path(self, path: str) -> Path | None:
        return None

    def content_hash(self, path: str) -> bytes | None:
        return self._reader.entry_meta(path).content_hash

    def close(self) -> None:
        self._reader.close()

    def __enter__(self) -> PakVFS:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class LayeredVFS:
    """Priority-ordered overlay VFS stack (higher priority wins, LIFO on ties)."""

    def __init__(self) -> None:
        self._layers: list[tuple[str, int, int, VFSBackend]] = []
        self._seq = 0

    def add(self, name: str, backend: VFSBackend, /, *, priority: int = 0) -> None:
        """Mount a named layer (replaces existing layer with the same name)."""
        self.remove(name, close=False)
        self._seq += 1
        self._layers.append((name, priority, self._seq, backend))
        self._layers.sort(key=lambda item: (item[1], item[2]), reverse=True)

    def remove(self, name: str, /, *, close: bool = True) -> bool:
        """Unmount a named layer; returns True if it existed."""
        for idx, (layer_name, _, _, backend) in enumerate(self._layers):
            if layer_name == name:
                self._layers.pop(idx)
                if close:
                    backend.close()
                return True
        return False

    @property
    def layers(self) -> tuple[str, ...]:
        """Layer names in resolution order (highest priority first)."""
        return tuple(name for name, _, _, _ in self._layers)

    def read_bytes(self, path: str) -> bytes:
        normalize_vfs_path(path)
        for _, _, _, backend in self._layers:
            if backend.is_file(path):
                return backend.read_bytes(path)
        raise AssetNotFoundError(f"Asset not found in any VFS layer: {path}")

    def read_text(self, path: str, /, *, encoding: str = "utf-8") -> str:
        return self.read_bytes(path).decode(encoding)

    def read_json(self, path: str) -> dict:
        return json.loads(self.read_text(path))

    def exists(self, path: str) -> bool:
        return any(backend.exists(path) for _, _, _, backend in self._layers)

    def is_file(self, path: str) -> bool:
        return any(backend.is_file(path) for _, _, _, backend in self._layers)

    def is_dir(self, path: str) -> bool:
        return any(backend.is_dir(path) for _, _, _, backend in self._layers)

    def list_dir(self, path: str = "") -> list[str]:
        items: set[str] = set()
        for _, _, _, backend in self._layers:
            items.update(backend.list_dir(path))
        return sorted(items)

    def glob(self, directory: str, pattern: str) -> list[str]:
        items: set[str] = set()
        for _, _, _, backend in self._layers:
            items.update(backend.glob(directory, pattern))
        return sorted(items)

    def resolve_path(self, path: str) -> Path | None:
        for _, _, _, backend in self._layers:
            if backend.is_file(path):
                return backend.resolve_path(path)
        return None

    def content_hash(self, path: str) -> bytes | None:
        normalize_vfs_path(path)
        for _, _, _, backend in self._layers:
            if backend.is_file(path):
                return backend.content_hash(path)
        raise AssetNotFoundError(f"Asset not found in any VFS layer: {path}")

    def close(self) -> None:
        for _, _, _, backend in self._layers:
            backend.close()
        self._layers.clear()

    def __enter__(self) -> LayeredVFS:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
