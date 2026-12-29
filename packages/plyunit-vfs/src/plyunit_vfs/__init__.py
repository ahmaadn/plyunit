"""Virtual File System for plyunit (lazy public facade)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from plyunit_vfs._pak_reader import PakReader
    from plyunit_vfs.backends import FolderVFS, LayeredVFS, PakVFS, VFSBackend
    from plyunit_vfs.exceptions import (
        AssetNotFoundError,
        PakFormatError,
        PakIntegrityError,
        PathTraversalError,
        VFSError,
    )
    from plyunit_vfs.registry import get_vfs, is_mounted, mount, reset_vfs

__all__ = (
    "AssetNotFoundError",
    "FolderVFS",
    "LayeredVFS",
    "PakFormatError",
    "PakIntegrityError",
    "PakReader",
    "PakVFS",
    "PathTraversalError",
    "VFSBackend",
    "VFSError",
    "get_vfs",
    "is_mounted",
    "mount",
    "reset_vfs",
)

_EXPORTS: dict[str, tuple[str, str]] = {
    "AssetNotFoundError": ("plyunit_vfs.exceptions", "AssetNotFoundError"),
    "FolderVFS": ("plyunit_vfs.backends", "FolderVFS"),
    "LayeredVFS": ("plyunit_vfs.backends", "LayeredVFS"),
    "PakFormatError": ("plyunit_vfs.exceptions", "PakFormatError"),
    "PakIntegrityError": ("plyunit_vfs.exceptions", "PakIntegrityError"),
    "PakReader": ("plyunit_vfs._pak_reader", "PakReader"),
    "PakVFS": ("plyunit_vfs.backends", "PakVFS"),
    "PathTraversalError": ("plyunit_vfs.exceptions", "PathTraversalError"),
    "VFSBackend": ("plyunit_vfs.backends", "VFSBackend"),
    "VFSError": ("plyunit_vfs.exceptions", "VFSError"),
    "get_vfs": ("plyunit_vfs.registry", "get_vfs"),
    "is_mounted": ("plyunit_vfs.registry", "is_mounted"),
    "mount": ("plyunit_vfs.registry", "mount"),
    "reset_vfs": ("plyunit_vfs.registry", "reset_vfs"),
}


def __getattr__(name: str) -> object:
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod_name, attr_name = target
    mod = __import__(mod_name, fromlist=[attr_name])
    value = getattr(mod, attr_name)
    globals()[name] = value
    return value
