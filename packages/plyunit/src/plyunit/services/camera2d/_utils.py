"""Service-local helpers for Camera2D."""

from __future__ import annotations


def _smooth_approach(val: float, target: float, slowness: float, dt: float) -> float:
    """Pygpen ``smooth_approach``: ease toward the target with slowness.

    Args:
        val: Current value.
        target: The target to chase.
        slowness: Easing factor. ``<= 0`` = snap directly to the target.
        dt: Delta time (seconds).

    Returns:
        The new value after easing.
    """
    if slowness <= 0.0:
        return target
    return val + (target - val) / slowness * min(dt, slowness)


