"""LRU cache for shaped text quads."""

from __future__ import annotations

from collections import OrderedDict

from ._models import ShapedText
from ._types import ShapeKey


class ShapeCache:
    """Bounded least-recently-used cache of shaped text."""

    def __init__(self, maxsize: int = 256) -> None:
        """Initialize the cache.

        Args:
            maxsize: Maximum entries; zero disables caching.

        Raises:
            ValueError: If the capacity is negative.
        """
        if maxsize < 0:
            raise ValueError("shape cache capacity must not be negative")
        self._maxsize = maxsize
        self._store: OrderedDict[ShapeKey, ShapedText] = OrderedDict()

    def get(self, key: ShapeKey) -> ShapedText | None:
        """Return a cached shape, refreshing its recency, or ``None`` on a miss."""
        value = self._store.get(key)
        if value is not None:
            self._store.move_to_end(key)
        return value

    def set(self, key: ShapeKey, value: ShapedText) -> None:
        """Store a shape, evicting the least recently used entry if necessary."""
        if self._maxsize == 0:
            return
        self._store[key] = value
        self._store.move_to_end(key)
        if len(self._store) > self._maxsize:
            self._store.popitem(last=False)

    def clear(self) -> None:
        """Discard all cached shapes."""
        self._store.clear()
