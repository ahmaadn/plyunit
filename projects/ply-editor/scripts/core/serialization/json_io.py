"""Safe and atomic JSON persistence helpers."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def write_json_atomic(path: Path, data: dict[str, Any]) -> bool:
    """Write a dict as JSON atomically (temp file + ``os.replace``)."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            dir=str(path.parent), prefix=path.name, suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            os.replace(tmp_name, path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name)
            raise
        return True
    except OSError:
        logger.exception("Failed to write %s", path)
        return False


def read_json_safe(path: Path) -> dict[str, Any] | None:
    """Read a JSON file; ``None`` when missing, corrupt, or not an object."""
    if not path.is_file():
        return None
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError):
        logger.exception("Failed to read %s", path)
        _backup_corrupt(path)
        return None
    if not isinstance(raw, dict):
        logger.warning("%s is not a JSON object, ignored", path)
        _backup_corrupt(path)
        return None
    return raw


def delete_file_safe(path: Path) -> bool:
    """Delete ``path`` if it exists; return ``True`` when removed."""
    if not path.exists():
        return False
    try:
        path.unlink()
        return True
    except OSError:
        logger.warning("Failed to delete %s", path, exc_info=True)
        return False


def _backup_corrupt(path: Path) -> None:
    """Copy a corrupt file aside so the user can inspect it later."""
    try:
        backup = path.with_suffix(path.suffix + ".bak")
        backup.write_bytes(path.read_bytes())
        logger.warning("Corrupt file backed up to %s", backup)
    except OSError:
        logger.exception("Failed to back up %s", path)
