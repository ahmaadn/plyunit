"""Field drawer registry supporting both semantic ``kind`` and Python types."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from imgui_bundle import imgui

from scripts.core.schema import FieldSpec

__all__ = (
    "FieldDrawer",
    "draw_angle",
    "draw_asset",
    "draw_bool",
    "draw_color",
    "draw_float",
    "draw_int",
    "draw_str",
    "field_drawer_for",
    "field_drawer_for_kind",
    "field_drawer_for_spec",
    "register_field",
    "register_field_kind",
)

FieldDrawer = Callable[[str, Any, FieldSpec], tuple[bool, Any]]

_FIELD_DRAWERS: dict[Any, FieldDrawer] = {}
_KIND_DRAWERS: dict[str, FieldDrawer] = {}


def register_field(py_type: Any) -> Callable[[FieldDrawer], FieldDrawer]:
    def decorator(fn: FieldDrawer) -> FieldDrawer:
        _FIELD_DRAWERS[py_type] = fn
        return fn

    return decorator


def register_field_kind(kind: str) -> Callable[[FieldDrawer], FieldDrawer]:
    def decorator(fn: FieldDrawer) -> FieldDrawer:
        _KIND_DRAWERS[kind] = fn
        return fn

    return decorator


def field_drawer_for(py_type: Any) -> FieldDrawer | None:
    return _FIELD_DRAWERS.get(py_type)


def field_drawer_for_kind(kind: str) -> FieldDrawer | None:
    return _KIND_DRAWERS.get(kind)


def field_drawer_for_spec(spec: FieldSpec) -> FieldDrawer | None:
    """Resolve drawer by ``spec.meta.kind`` first, then ``spec.py_type``."""
    if spec.meta.kind is not None:
        by_kind = _KIND_DRAWERS.get(spec.meta.kind)
        if by_kind is not None:
            return by_kind
    return _FIELD_DRAWERS.get(spec.py_type)


@register_field(bool)
def draw_bool(label: str, value: bool, spec: FieldSpec) -> tuple[bool, bool]:
    _ = spec
    return imgui.checkbox(label, value)


@register_field(int)
def draw_int(label: str, value: int, spec: FieldSpec) -> tuple[bool, int]:
    low = int(spec.meta.min) if spec.meta.min is not None else 0
    high = int(spec.meta.max) if spec.meta.max is not None else 0
    return imgui.drag_int(label, value, spec.meta.speed, low, high)


@register_field(float)
def draw_float(label: str, value: float, spec: FieldSpec) -> tuple[bool, float]:
    low = spec.meta.min if spec.meta.min is not None else 0.0
    high = spec.meta.max if spec.meta.max is not None else 0.0
    return imgui.drag_float(label, value, spec.meta.speed, low, high)


@register_field(str)
def draw_str(label: str, value: str, spec: FieldSpec) -> tuple[bool, str]:
    _ = spec
    return imgui.input_text(label, value)


@register_field_kind("angle")
def draw_angle(label: str, value: float, spec: FieldSpec) -> tuple[bool, float]:
    low = spec.meta.min if spec.meta.min is not None else -360.0
    high = spec.meta.max if spec.meta.max is not None else 360.0
    return imgui.drag_float(label, float(value), spec.meta.speed, low, high, "%.1f°")


@register_field_kind("color")
def draw_color(
    label: str, value: tuple[int, int, int, int], spec: FieldSpec
) -> tuple[bool, tuple[int, int, int, int]]:
    _ = spec
    rgba_f = [c / 255.0 for c in value]
    changed, new_f = imgui.color_edit4(label, rgba_f)
    if not changed:
        return False, value
    new_u8 = (
        max(0, min(255, round(new_f[0] * 255.0))),
        max(0, min(255, round(new_f[1] * 255.0))),
        max(0, min(255, round(new_f[2] * 255.0))),
        max(0, min(255, round(new_f[3] * 255.0))),
    )
    return True, new_u8


@register_field_kind("asset")
@register_field_kind("texture")
def draw_asset(label: str, value: str, spec: FieldSpec) -> tuple[bool, str]:
    _ = spec
    return imgui.input_text(label, value)
