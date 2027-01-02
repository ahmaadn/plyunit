"""Unified asset IO layer supporting strict vfs:// / uid:// URIs and plyunit-vfs."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

from plyunit.utils.exceptions import AssetNotFoundError, InvalidAssetURIError
from plyunit.utils.paths import resolve_inside
from plyunit.utils.vfs_uri import (
    ASSET_SCHEME,
    compute_content_hash,
    is_asset_uri,
    normalize_rel_posix_path,
    parse_asset_uri,
)

if TYPE_CHECKING:
    from plyunit.utils.meta_registry import MetaRegistry

__all__ = (
    "get_asset_root",
    "get_meta_registry",
    "get_vfs",
    "glob",
    "is_dir",
    "is_file",
    "is_pak_vfs",
    "list_dir",
    "load_disk",
    "mount_vfs",
    "read_bytes",
    "read_bytes_with_hash",
    "read_json",
    "read_json_os",
    "read_text",
    "reset_io_state",
    "resolve_asset_uri",
    "set_asset_root",
    "set_meta_registry",
    "write_json",
)

_asset_root: Path | None = None
_meta_registry: MetaRegistry | None = None


def set_asset_root(base_dir: str | Path | None) -> Path | None:
    """Set the single project asset root used for ``vfs://`` when VFS is absent."""
    global _asset_root
    _asset_root = Path(base_dir).resolve() if base_dir is not None else None
    return _asset_root


def get_asset_root() -> Path | None:
    """Return the configured single project asset root, or ``None``."""
    return _asset_root


def set_meta_registry(registry: MetaRegistry | None) -> None:
    """Attach the active ``MetaRegistry`` used to resolve ``uid://`` URIs."""
    global _meta_registry
    _meta_registry = registry


def get_meta_registry() -> MetaRegistry | None:
    """Return the active ``MetaRegistry``, or ``None``."""
    return _meta_registry


def reset_io_state() -> None:
    """Clear asset root, meta registry, and reset plyunit_vfs if installed."""
    global _asset_root, _meta_registry
    _asset_root = None
    _meta_registry = None
    try:
        import plyunit_vfs
    except ImportError:
        return
    plyunit_vfs.reset_vfs()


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
    set_asset_root(base_dir)
    try:
        import plyunit_vfs
    except ImportError:
        return
    if not plyunit_vfs.is_mounted():
        plyunit_vfs.mount(plyunit_vfs.FolderVFS(base_dir))


def is_pak_vfs() -> bool:
    """Return True when a non-filesystem (e.g. PakVFS) backend is mounted."""
    vfs = get_vfs()
    return vfs is not None and vfs.resolve_path("") is None


def resolve_asset_uri(uri: str) -> tuple[str, str | None, str | None]:
    """Parse ``vfs://`` or ``uid://`` into ``(canonical_rel_posix, sub_asset, uid)``.

    Raises:
        InvalidAssetURIError: If ``uri`` is not a valid ``vfs://`` or ``uid://`` URI.
        AssetNotFoundError: If a ``uid://`` URI is absent from the active registry.
    """
    parsed = parse_asset_uri(uri)
    if parsed.scheme == "uid":
        if _meta_registry is None:
            raise AssetNotFoundError(
                f"Cannot resolve '{uri}': no MetaRegistry is active"
            )
        entry = _meta_registry.resolve_uid(parsed.path)
        return entry.path, parsed.sub_asset, entry.uid

    uid: str | None = None
    if _meta_registry is not None:
        meta_entry = _meta_registry.lookup_path(parsed.path)
        if meta_entry is not None:
            uid = meta_entry.uid
    return parsed.path, parsed.sub_asset, uid


def _resolve_vfs_relpath_for_dir(uri: str) -> str:
    """Parse a directory URI allowing empty root (``vfs://``)."""
    if not isinstance(uri, str) or not uri.startswith(ASSET_SCHEME):
        raise InvalidAssetURIError(
            f"Folder URI must start with '{ASSET_SCHEME}': {uri!r}"
        )
    body = uri[len(ASSET_SCHEME) :]
    if not body:
        return ""
    return normalize_rel_posix_path(body)


def _pak_relpath(path: Path, base_dir: Path) -> tuple[Any, str] | None:
    """Return (vfs, posix_relpath) only when a non-filesystem VFS is active."""
    vfs = get_vfs()
    if vfs is None or vfs.resolve_path("") is None:
        return None
    try:
        rel = path.resolve().relative_to(base_dir.resolve()).as_posix()
    except ValueError:
        return None
    return vfs, ("" if rel == "." else rel)


def _require_root_for_vfs() -> Path:
    if _asset_root is None:
        raise AssetNotFoundError(
            "No VFS backend or asset root is configured; call plyunit.init() "
            "or set_asset_root() before loading vfs:// assets."
        )
    return _asset_root


def _read_vfs_bytes(rel_posix: str) -> tuple[bytes, str | None]:
    """Read normalized relative POSIX path from VFS or configured asset root."""
    vfs = get_vfs()
    if vfs is not None:
        if not vfs.is_file(rel_posix):
            raise AssetNotFoundError(f"Asset not found: {ASSET_SCHEME}{rel_posix}")
        digest_bytes = vfs.content_hash(rel_posix)
        data = bytes(vfs.read_bytes(rel_posix))
        digest_hex = digest_bytes.hex() if digest_bytes is not None else None
        return data, digest_hex

    root = _require_root_for_vfs()
    target = resolve_inside(root, rel_posix)
    if not target.is_file():
        raise AssetNotFoundError(f"Asset not found: {ASSET_SCHEME}{rel_posix}")
    return target.read_bytes(), None


def read_bytes(path: str | Path, /, *, base_dir: Path | None = None) -> bytes:
    """Read raw bytes from ``vfs://`` / ``uid://`` URI or explicit base path."""
    if isinstance(path, str) and is_asset_uri(path):
        rel_posix, _, _ = resolve_asset_uri(path)
        data, _ = _read_vfs_bytes(rel_posix)
        return data

    vfs = get_vfs()
    if vfs is not None and vfs.resolve_path("") is None:
        if base_dir is not None:
            try:
                rel = Path(path).resolve().relative_to(base_dir.resolve()).as_posix()
            except ValueError:
                raise AssetNotFoundError(
                    f"Path '{path}' is outside PakVFS base_dir '{base_dir}'"
                ) from None
            return bytes(vfs.read_bytes("" if rel == "." else rel))
        raise AssetNotFoundError(
            f"Refusing OS disk fallback for '{path}' while PakVFS is mounted; "
            f"use '{ASSET_SCHEME}...' or pass base_dir."
        )
    return Path(path).read_bytes()


def read_bytes_with_hash(uri: str) -> tuple[bytes, str]:
    """Read raw bytes and return ``(data, sha256_hex)`` for a ``vfs://``/``uid://`` URI.

    In ``PakVFS`` mode the precomputed blob digest is reused directly without
    re-hashing the payload.
    """
    rel_posix, _, _ = resolve_asset_uri(uri)
    data, precomputed = _read_vfs_bytes(rel_posix)
    return data, (
        precomputed if precomputed is not None else compute_content_hash(data)
    )


def read_text(
    path: str | Path,
    /,
    *,
    base_dir: Path | None = None,
    encoding: str = "utf-8",
) -> str:
    """Read text from ``vfs://`` / ``uid://`` URI or explicit base path."""
    return read_bytes(path, base_dir=base_dir).decode(encoding)


@contextmanager
def load_disk(path: str | Path, /, *, base_dir: Path | None = None) -> Iterator[bytes]:
    """Yield raw asset bytes and drop the Python buffer reference on exit."""
    data = read_bytes(path, base_dir=base_dir)
    try:
        yield data
    finally:
        del data


def is_file(path: str | Path, base_dir: Path | None = None) -> bool:
    """Return True if ``path`` (URI or ``Path``) refers to an existing file."""
    if isinstance(path, str) and is_asset_uri(path):
        try:
            rel_posix, _, _ = resolve_asset_uri(path)
        except AssetNotFoundError:
            return False
        vfs = get_vfs()
        if vfs is not None:
            return bool(vfs.is_file(rel_posix))
        if _asset_root is None:
            return False
        return resolve_inside(_asset_root, rel_posix).is_file()

    p = Path(path)
    if base_dir is not None:
        pair = _pak_relpath(p, base_dir)
        if pair is not None:
            return bool(pair[0].is_file(pair[1]))
    elif is_pak_vfs():
        return False
    return p.is_file()


def is_dir(path: str | Path, base_dir: Path | None = None) -> bool:
    """Return True if ``path`` (URI or ``Path``) refers to an existing directory."""
    if isinstance(path, str) and path.startswith(ASSET_SCHEME):
        rel_posix = _resolve_vfs_relpath_for_dir(path)
        vfs = get_vfs()
        if vfs is not None:
            return bool(vfs.is_dir(rel_posix))
        if _asset_root is None:
            return False
        try:
            target = (
                _asset_root if not rel_posix else resolve_inside(_asset_root, rel_posix)
            )
            return target.is_dir()
        except ValueError:
            return False

    p = Path(path)
    if base_dir is not None:
        pair = _pak_relpath(p, base_dir)
        if pair is not None:
            return bool(pair[0].is_dir(pair[1]))
    elif is_pak_vfs():
        return False
    return p.is_dir()


def list_dir(path: str | Path, base_dir: Path | None = None) -> list[Any]:
    """List direct entries of a directory URI (``vfs://...`` strings) or ``Path``."""
    if isinstance(path, str) and path.startswith(ASSET_SCHEME):
        rel_posix = _resolve_vfs_relpath_for_dir(path)
        vfs = get_vfs()
        if vfs is not None:
            return [f"{ASSET_SCHEME}{rel}" for rel in vfs.list_dir(rel_posix)]
        root = _require_root_for_vfs()
        target = root if not rel_posix else resolve_inside(root, rel_posix)
        return [
            f"{ASSET_SCHEME}{item.relative_to(root).as_posix()}"
            for item in sorted(target.iterdir())
        ]

    p = Path(path)
    if base_dir is not None:
        pair = _pak_relpath(p, base_dir)
        if pair is not None:
            base = base_dir.resolve()
            return [base / rel for rel in pair[0].list_dir(pair[1])]
    return sorted(p.iterdir())


def glob(path: str | Path, base_dir: Path | None, pattern: str) -> list[Any]:
    """Glob files inside a directory URI (returns ``vfs://...`` strings) or ``Path``."""
    if isinstance(path, str) and path.startswith(ASSET_SCHEME):
        rel_posix = _resolve_vfs_relpath_for_dir(path)
        vfs = get_vfs()
        if vfs is not None:
            return [f"{ASSET_SCHEME}{rel}" for rel in vfs.glob(rel_posix, pattern)]
        root = _require_root_for_vfs()
        target = root if not rel_posix else resolve_inside(root, rel_posix)
        matches: list[str] = []
        for item in sorted(target.glob(pattern)):
            resolved = item.resolve()
            if not resolved.is_relative_to(root):
                raise ValueError(f"Glob match escapes asset root: {item}")
            if resolved.is_file():
                matches.append(f"{ASSET_SCHEME}{resolved.relative_to(root).as_posix()}")
        return matches

    p = Path(path)
    if base_dir is not None:
        pair = _pak_relpath(p, base_dir)
        if pair is not None:
            base = base_dir.resolve()
            return [base / rel for rel in pair[0].glob(pair[1], pattern)]
    return sorted(p.glob(pattern))


def read_json(path: str | Path, /, *, base_dir: Path | None = None) -> dict:
    """Read JSON from a ``vfs://`` / ``uid://`` URI or explicit base path."""
    return json.loads(read_text(path, base_dir=base_dir))


def read_json_os(path: str | Path, /, *, encoding: str = "utf-8") -> dict:
    """Read a non-asset JSON file directly from the OS filesystem (e.g. AppConfig)."""
    return json.loads(Path(path).read_text(encoding=encoding))


def write_json(path: str | Path, data: object) -> None:
    """Write a Python object to a writable OS file as JSON."""
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)
