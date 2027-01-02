"""Utility subpackage: math, geometry, IO, text, and data structures."""

from . import (
    asset_registry as asset_registry,
    exceptions as exceptions,
    ffi as ffi,
    io as io,
    math as math,
    meta_registry as meta_registry,
    rendering as rendering,
    vfs_uri as vfs_uri,
)
from .paths import resolve_config_resource, resolve_inside
from .rects import full_rect, iter_region_rects, parse_rect, shift_rect
from .text import bstr

__all__ = (
    "asset_registry",
    "bstr",
    "exceptions",
    "ffi",
    "full_rect",
    "io",
    "iter_region_rects",
    "math",
    "meta_registry",
    "parse_rect",
    "rendering",
    "resolve_config_resource",
    "resolve_inside",
    "shift_rect",
    "vfs_uri",
)
