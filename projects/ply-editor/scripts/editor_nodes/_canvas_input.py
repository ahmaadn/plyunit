"""Shared viewport pan, zoom, and color helpers for editor canvas nodes."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pyray as pr

from scripts.core import limits

if TYPE_CHECKING:
    import plyunit
    from plyunit.core.types import ColorType
    from scripts.editor_nodes.editor_camera import CameraCanvas2D

__all__ = ("handle_pan", "handle_zoom", "rgba_color")


def rgba_color(rgba: ColorType) -> pr.Color:
    """Convert an RGBA tuple into a raylib ``pr.Color``."""
    return pr.Color(rgba[0], rgba[1], rgba[2], rgba[3])


def handle_zoom(
    camera: CameraCanvas2D | None,
    mouse: plyunit.Mouse | None,
    *,
    imgui_wants_mouse: bool,
) -> None:
    """Apply mouse-wheel zoom to ``camera`` when the viewport owns the cursor."""
    if imgui_wants_mouse or mouse is None or camera is None:
        return
    wheel = mouse.get_wheel_move()
    if wheel:
        camera.zoom_by(wheel * limits.ZOOM_STEP)


def handle_pan(
    camera: CameraCanvas2D | None,
    mouse: plyunit.Mouse | None,
    *,
    panning: bool,
    imgui_wants_mouse: bool,
    modifier_down: bool,
    require_modifier_held: bool = False,
) -> bool:
    """Update camera pan state (middle mouse or modifier+left drag)."""
    if mouse is None or camera is None:
        return panning
    middle = mouse.is_down("middle")
    left = mouse.is_down("left")
    alt_or_space_drag = modifier_down and left

    if panning:
        keep_panning = (
            (middle or alt_or_space_drag) if require_modifier_held else (middle or left)
        )
        if not keep_panning:
            return False
        mx, my = mouse.movement
        zoom = camera.effective_zoom()
        if zoom > 0.0:
            camera.pan_by(-mx / zoom, -my / zoom)
        return True

    return (middle or alt_or_space_drag) and not imgui_wants_mouse
