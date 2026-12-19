"""Field drawer registry matching REFACTOR.md."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from imgui_bundle import imgui

from scripts.core.schema import FieldSpec

__all__ = (
    "FieldDrawer",
    "draw_bool",
    "draw_float",
    "draw_int",
    "draw_str",
    "field_drawer_for",
    "register_field",
)

FieldDrawer = Callable[[str, Any, FieldSpec], tuple[bool, Any]]

_FIELD_DRAWERS: dict[Any, FieldDrawer] = {}


def register_field(py_type: Any) -> Callable[[FieldDrawer], FieldDrawer]:
    def decorator(fn: FieldDrawer) -> FieldDrawer:
        _FIELD_DRAWERS[py_type] = fn
        return fn

    return decorator


def field_drawer_for(py_type: Any) -> FieldDrawer | None:
    return _FIELD_DRAWERS.get(py_type)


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
