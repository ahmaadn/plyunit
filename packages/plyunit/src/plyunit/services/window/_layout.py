"""Pure virtual-canvas layout and coordinate conversion math (no raylib)."""

from __future__ import annotations

import math

from ._types import ScaleMode, Viewport

__all__ = (
    "compute_viewport",
    "compute_virtual_size",
    "virtual_to_window",
    "window_to_virtual",
)


def _validate_positive_size(size: tuple[int, int], label: str) -> tuple[int, int]:
    """Validate and normalize a ``(width, height)`` pair to positive ints."""
    width, height = int(size[0]), int(size[1])
    if width <= 0 or height <= 0:
        raise ValueError(f"{label} dimensions must be > 0, got {width}x{height}")
    return width, height


def compute_virtual_size(
    window_size: tuple[int, int],
    base_size: tuple[int, int],
    mode: ScaleMode,
) -> tuple[int, int]:
    """Return the active virtual canvas size for ``window_size`` and ``mode``.

    In :attr:`ScaleMode.EXPAND`, the virtual canvas matches ``window_size``
    so extra window area reveals more of the world at 1:1 scale.
    """
    win = _validate_positive_size(window_size, "window_size")
    base = _validate_positive_size(base_size, "base_size")
    return win if mode is ScaleMode.EXPAND else base


def compute_viewport(
    window_size: tuple[int, int],
    virtual_size: tuple[int, int],
    mode: ScaleMode,
) -> Viewport:
    """Compute the destination rectangle and scale factors inside the window."""
    win_w, win_h = _validate_positive_size(window_size, "window_size")
    virt_w, virt_h = _validate_positive_size(virtual_size, "virtual_size")

    if mode is ScaleMode.STRETCH:
        return Viewport(
            x=0.0,
            y=0.0,
            width=float(win_w),
            height=float(win_h),
            scale_x=win_w / virt_w,
            scale_y=win_h / virt_h,
        )

    if mode is ScaleMode.EXPAND:
        scale = 1.0
    else:
        fit = min(win_w / virt_w, win_h / virt_h)
        scale = (
            float(math.floor(fit)) if mode is ScaleMode.INTEGER and fit >= 1.0 else fit
        )

    width = virt_w * scale
    height = virt_h * scale
    return Viewport(
        x=float(math.floor((win_w - width) / 2.0)),
        y=float(math.floor((win_h - height) / 2.0)),
        width=width,
        height=height,
        scale_x=scale,
        scale_y=scale,
    )


def window_to_virtual(
    x: float,
    y: float,
    viewport: Viewport,
) -> tuple[float, float]:
    """Convert physical window pixel coordinates into virtual canvas space."""
    return (
        (float(x) - viewport.x) / viewport.scale_x,
        (float(y) - viewport.y) / viewport.scale_y,
    )


def virtual_to_window(
    x: float,
    y: float,
    viewport: Viewport,
) -> tuple[float, float]:
    """Convert virtual canvas coordinates into physical window pixel space."""
    return (
        float(x) * viewport.scale_x + viewport.x,
        float(y) * viewport.scale_y + viewport.y,
    )
