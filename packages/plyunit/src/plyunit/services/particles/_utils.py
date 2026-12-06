"""Service-local helpers for particle textures and colors."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np


def _raw_texture_identity(texture: Any) -> int:
    """Return a stable identity integer for grouping sprites by GPU texture."""
    raw = getattr(texture, "raw_texture", None)
    if raw is not None:
        raw_id = getattr(raw, "id", None)
        if isinstance(raw_id, int) and not isinstance(raw_id, bool):
            return raw_id
        return id(raw)
    return id(texture)


def _is_multi_texture(frames: Sequence[Any]) -> bool:
    """Return ``True`` if frames span more than one underlying GPU texture."""
    if len(frames) <= 1:
        return False
    first = _raw_texture_identity(frames[0])
    return any(_raw_texture_identity(f) != first for f in frames[1:])


def _clip_u8_array(val: Any) -> Any:
    """Clamp scalar or array-like color values into ``[0, 255]`` uint8."""
    if isinstance(val, (int, np.integer)):
        return 0 if val < 0 else (255 if val > 255 else int(val))
    arr = np.asarray(val)
    if np.issubdtype(arr.dtype, np.floating):
        return np.clip(arr, 0.0, 255.0).astype(np.uint8)
    return np.clip(arr, 0, 255).astype(np.uint8)


