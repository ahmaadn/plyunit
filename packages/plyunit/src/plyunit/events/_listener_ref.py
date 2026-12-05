"""Shared weak/strong callback reference wrapper for Signal and EventBus."""

from __future__ import annotations

from collections.abc import Callable
from weakref import WeakMethod


class _ListenerRef:
    """Listener reference holding a weakref for bound methods.

    Bound methods (``obj.method``) are held via ``WeakMethod`` so the listener
    is released automatically when the ``obj`` instance is garbage-collected.
    Plain functions are held strongly because they have no lifecycle owner.

    Attributes:
        _strong: Strongly held callable (plain function), or ``None``.
        _weak: ``WeakMethod`` for a bound method, or ``None``.
    """

    __slots__ = ("_strong", "_weak")

    def __init__(self, callback: Callable[..., None]) -> None:
        """Create a ``_ListenerRef`` from a callback.

        Args:
            callback: A plain callable or a bound method.
        """
        self._strong: Callable[..., None] | None = None
        self._weak: Callable[[], Callable[..., None] | None] | None = None
        if hasattr(callback, "__self__") and callback.__self__ is not None:
            self._weak = WeakMethod(callback)
            return
        self._strong = callback

    def resolve(self) -> Callable[..., None] | None:
        """Resolve the original callable, or ``None`` if the target was GC'd.

        Returns:
            Callable[..., None] | None: The live callable, or ``None`` if the
            bound method target has been garbage-collected.
        """
        if self._strong is not None:
            return self._strong
        if self._weak is None:
            return None
        return self._weak()

    def matches(self, callback: Callable[..., None]) -> bool:
        """Check whether this ref belongs to the same ``callback``.

        Args:
            callback: The callable to match against.

        Returns:
            True if the resolved callable equals ``callback``.
        """
        resolved = self.resolve()
        return resolved is not None and resolved == callback
