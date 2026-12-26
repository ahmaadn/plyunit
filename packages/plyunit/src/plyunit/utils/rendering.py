"""Rendering layer and pass-hashing helpers shared across engine subsystems."""

from __future__ import annotations

_DEPTH_SORT_LAYERS: frozenset[int] = frozenset()
_PASS_HASH_CACHE: dict[str, int] = {}
_PASS_HASH_CACHE_LIMIT = 256


def set_depth_sort_layers(layers: set[int] | frozenset[int]) -> None:
    """Sets the layers that require depth sorting.

    Args:
        layers: Layer IDs whose sprites must be depth-sorted.
    """
    global _DEPTH_SORT_LAYERS
    _DEPTH_SORT_LAYERS = frozenset(x for x in layers)


def is_depth_sorted_layer(layer: int, y_sort: bool) -> bool:
    """Returns whether ``layer`` requires depth sorting.

    Args:
        layer: Layer ID to check.
        y_sort: Global y-sort flag; when ``True`` every layer is sorted.

    Returns:
        ``True`` if ``y_sort`` is set or ``layer`` is a registered
        depth-sorted layer.
    """
    return y_sort or layer in _DEPTH_SORT_LAYERS


def pass_name_hash(name: str) -> int:
    """FNV-1a hash of a pass name, with a memo dict.

    Pass names are a small, stable set (``world``/``ui``/custom user
    passes); without the memo, strings would be re-hashed per sprite
    per frame.
    """
    cached = _PASS_HASH_CACHE.get(name)
    if cached is not None:
        return cached
    h = 2166136261
    for ch in name.encode("utf-8"):
        h ^= ch
        h = (h * 16777619) & 0xFFFFFFFF
    if h >= 0x80000000:
        h -= 0x100000000
    if len(_PASS_HASH_CACHE) < _PASS_HASH_CACHE_LIMIT:
        _PASS_HASH_CACHE[name] = h
    return h
