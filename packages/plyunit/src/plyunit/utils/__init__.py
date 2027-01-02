"""Utility subpackage: math, geometry, IO, text, and data structures."""

from . import (
    exceptions as exceptions,
    ffi as ffi,
    io as io,
    math as math,
    meta_registry as meta_registry,
    rendering as rendering,
    resource_store as resource_store,
    vfs_uri as vfs_uri,
)
from .paths import resolve_config_resource, resolve_inside
from .rects import full_rect, iter_region_rects, parse_rect, shift_rect
from .text import bstr

__all__ = (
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
    "resource_store",
    "shift_rect",
    "vfs_uri",
)
