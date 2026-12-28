"""Atomic file replacement helpers for :mod:`plyunit.services.user_storage`."""

from __future__ import annotations

import contextlib
import os
import tempfile
from pathlib import Path

__all__ = ("write_bytes_file",)


def write_bytes_file(path: Path, data: bytes, *, atomic: bool) -> Path:
    """Write ``data`` to ``path``, optionally via temp file + fsync + replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not atomic:
        path.write_bytes(data)
        return path

    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp_path.unlink(missing_ok=True)
        raise
    return path
