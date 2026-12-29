"""Global process-level VFS mount registry."""

from __future__ import annotations

from plyunit_vfs.backends import VFSBackend

_CURRENT_VFS: VFSBackend | None = None


def mount(backend: VFSBackend) -> None:
    """Mount the active VFS backend (replaces any previously mounted one)."""
    global _CURRENT_VFS
    if _CURRENT_VFS is not None and _CURRENT_VFS is not backend:
        _CURRENT_VFS.close()
    _CURRENT_VFS = backend


def is_mounted() -> bool:
    """Return True if a VFS backend is currently mounted."""
    return _CURRENT_VFS is not None


def get_vfs() -> VFSBackend:
    """Return the active VFS backend or raise RuntimeError if not mounted."""
    if _CURRENT_VFS is None:
        raise RuntimeError(
            "No VFS backend is mounted. Call plyunit_vfs.mount(...) first."
        )
    return _CURRENT_VFS


def reset_vfs() -> None:
    """Close and unmount the current VFS backend (useful in tests)."""
    global _CURRENT_VFS
    if _CURRENT_VFS is not None:
        _CURRENT_VFS.close()
        _CURRENT_VFS = None
