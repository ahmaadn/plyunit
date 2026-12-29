"""JSON / file IO helpers with optional plyunit-vfs integration."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

__all__ = (
    "get_vfs",
    "glob",
    "is_dir",
    "is_file",
    "is_pak_vfs",
    "list_dir",
    "load_disk",
    "mount_vfs",
    "read_bytes",
    "read_json",
    "read_text",
    "write_json",
)


def get_vfs() -> Any | None:
    """Return the mounted plyunit_vfs backend, or None if unavailable/unmounted."""
    try:
        import plyunit_vfs
    except ImportError:
        return None
    if not plyunit_vfs.is_mounted():
        return None
    return plyunit_vfs.get_vfs()


def mount_vfs(base_dir: str | Path) -> None:
    """Mount FolderVFS(base_dir) in dev mode when plyunit-vfs is installed."""
    try:
        import plyunit_vfs
    except ImportError:
        return
    if not plyunit_vfs.is_mounted():
        plyunit_vfs.mount(plyunit_vfs.FolderVFS(base_dir))


def _pak_relpath(path: Path, base_dir: Path) -> tuple[Any, str] | None:
    """Return (vfs, posix_relpath) only when a non-filesystem VFS is active."""
    vfs = get_vfs()
    if vfs is None or vfs.resolve_path("") is not None:
        return None
    try:
        rel = path.resolve().relative_to(base_dir.resolve()).as_posix()
    except ValueError:
        return None
    return vfs, ("" if rel == "." else rel)


def is_pak_vfs() -> bool:
    """Return True when a non-filesystem (e.g. PakVFS) backend is mounted."""
    vfs = get_vfs()
    return vfs is not None and vfs.resolve_path("") is None


def read_bytes(path: str | Path, /, *, base_dir: Path | None = None) -> bytes:
    """Read raw bytes through the mounted VFS, or directly from disk."""
    vfs = get_vfs()
    if vfs is not None and vfs.resolve_path("") is None:
        if base_dir is not None:
            try:
                rel = Path(path).resolve().relative_to(base_dir.resolve()).as_posix()
                return bytes(vfs.read_bytes("" if rel == "." else rel))
            except ValueError:
                pass
        else:
            p = Path(path)
            if not p.is_absolute():
                rel = str(path).replace("\\", "/").lstrip("./")
                if vfs.is_file(rel):
                    return bytes(vfs.read_bytes(rel))
    return Path(path).read_bytes()


def read_text(
    path: str | Path,
    /,
    *,
    base_dir: Path | None = None,
    encoding: str = "utf-8",
) -> str:
    """Read text through the mounted VFS, or directly from disk."""
    return read_bytes(path, base_dir=base_dir).decode(encoding)


@contextmanager
def load_disk(path: str | Path, /, *, base_dir: Path | None = None) -> Iterator[bytes]:
    """Yield raw asset bytes and drop the Python buffer reference on exit."""
    data = read_bytes(path, base_dir=base_dir)
    try:
        yield data
    finally:
        del data


def is_file(path: Path, base_dir: Path) -> bool:
    pair = _pak_relpath(path, base_dir)
    if pair is not None:
        return bool(pair[0].is_file(pair[1]))
    return path.is_file()


def is_dir(path: Path, base_dir: Path) -> bool:
    pair = _pak_relpath(path, base_dir)
    if pair is not None:
        return bool(pair[0].is_dir(pair[1]))
    return path.is_dir()


def list_dir(path: Path, base_dir: Path) -> list[Path]:
    pair = _pak_relpath(path, base_dir)
    if pair is not None:
        base = base_dir.resolve()
        return [base / rel for rel in pair[0].list_dir(pair[1])]
    return sorted(path.iterdir())


def glob(path: Path, base_dir: Path, pattern: str) -> list[Path]:
    pair = _pak_relpath(path, base_dir)
    if pair is not None:
        base = base_dir.resolve()
        return [base / rel for rel in pair[0].glob(pair[1], pattern)]
    return sorted(path.glob(pattern))


def read_json(path: str | Path, /, *, base_dir: Path | None = None) -> dict:
    """Read JSON data from a file (or mounted PakVFS) and return it as a dict.

    Args:
        path: Path to the JSON file (str or ``Path``).
        base_dir: Optional VFS root directory used to compute a relative path
            when a non-filesystem VFS (e.g. ``PakVFS``) is mounted.

    Returns:
        dict: The Python object representing the JSON contents.
    """
    return json.loads(read_text(path, base_dir=base_dir))


def write_json(path: str | Path, data: object) -> None:
    """Write a Python object to a file as JSON.

    Args:
        path: Destination file path (str or ``Path``).
        data: Python object to serialize to JSON.
    """
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)
