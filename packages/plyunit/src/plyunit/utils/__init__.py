"""Utility subpackage: math, geometry, IO, text, and data structures."""

from . import ffi as ffi, io as io, math as math, rendering as rendering
from .paths import resolve_config_resource, resolve_inside
from .rects import full_rect, iter_region_rects, parse_rect, shift_rect
from .text import bstr

__all__ = (
    "bstr",
    "ffi",
    "full_rect",
    "io",
    "iter_region_rects",
    "math",
    "parse_rect",
    "rendering",
    "resolve_config_resource",
    "resolve_inside",
    "shift_rect",
)
