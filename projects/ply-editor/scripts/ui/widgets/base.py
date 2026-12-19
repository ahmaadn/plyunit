"""Base class for stateful, reusable ImGui UI components."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from scripts.ui.framework import theme

__all__ = ("Widget",)


class Widget:
    """Base class for stateful ImGui components.

    Each instance owns a unique ``id`` (analogous to ``key`` in web UI
    frameworks) and can isolate its ImGui ID stack via :meth:`scoped_id`
    so multiple instances coexist without ID collisions.
    """

    def __init__(self, widget_id: str) -> None:
        self.id = widget_id

    @contextmanager
    def scoped_id(self) -> Generator[None]:
        """Push ``self.id`` onto the ImGui ID stack for this component."""
        with theme.id_scope(self.id):
            yield
