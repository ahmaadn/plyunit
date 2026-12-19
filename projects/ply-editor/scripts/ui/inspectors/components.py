"""Component drawer registry matching REFACTOR.md."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from scripts.core.node_ref import NodeRef
    from scripts.services.history_service import HistoryService

__all__ = ("ComponentDrawer", "component_drawer_for", "register_component")

ComponentDrawer = Callable[[Any, Any, Any], None]

_COMPONENT_DRAWERS: dict[type, Callable[[NodeRef, Any, HistoryService], None]] = {}


def register_component(
    component_type: type,
) -> Callable[
    [Callable[[NodeRef, Any, HistoryService], None]],
    Callable[[NodeRef, Any, HistoryService], None],
]:
    def decorator(
        fn: Callable[[NodeRef, Any, HistoryService], None],
    ) -> Callable[[NodeRef, Any, HistoryService], None]:
        _COMPONENT_DRAWERS[component_type] = fn
        return fn

    return decorator


def component_drawer_for(
    component_type: type,
) -> Callable[[NodeRef, Any, HistoryService], None] | None:
    return _COMPONENT_DRAWERS.get(component_type)
