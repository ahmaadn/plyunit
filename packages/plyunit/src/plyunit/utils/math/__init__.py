"""Math helpers: clamp, lerp, and easing."""

from .curve2d import Curve2D, CurvePoint2D
from .easing import EASINGS, get_easing
from .geometry import (
    aabb_contains,
    aabb_from_center,
    aabb_intersection,
    aabb_intersects,
    aabb_union,
    contains,
    expand_aabb,
)
from .utils import clamp, finite_float, lerp, lerp_vector2

__all__ = (
    "EASINGS",
    "Curve2D",
    "CurvePoint2D",
    "aabb_contains",
    "aabb_from_center",
    "aabb_intersection",
    "aabb_intersects",
    "aabb_union",
    "clamp",
    "contains",
    "expand_aabb",
    "finite_float",
    "get_easing",
    "lerp",
    "lerp_vector2",
)
