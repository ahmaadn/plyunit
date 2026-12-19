"""Component drawer registry with default drawers for scene components."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any

from scripts.core.models.scene_components import Label, Sprite, Transform2D
from scripts.core.schema import iter_editable
from scripts.ui.inspectors.field_row import draw_field_row

if TYPE_CHECKING:
    from scripts.core.node_ref import NodeRef
    from scripts.services.history_service import HistoryService

__all__ = (
    "ComponentDrawer",
    "component_drawer_for",
    "draw_component_fields",
    "register_component",
)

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


def draw_component_fields(
    ref: NodeRef,
    component: Any,
    history: HistoryService,
    *,
    asset_ids: Sequence[str] = (),
) -> None:
    """Render every ``Editable`` schema field of ``component``."""
    for spec in iter_editable(type(component)):
        draw_field_row(ref, component, spec, history, asset_ids=asset_ids)


@register_component(Transform2D)
def draw_transform2d(
    ref: NodeRef, component: Transform2D, history: HistoryService
) -> None:
    draw_component_fields(ref, component, history)


@register_component(Sprite)
def draw_sprite(ref: NodeRef, component: Sprite, history: HistoryService) -> None:
    draw_component_fields(ref, component, history)


@register_component(Label)
def draw_label(ref: NodeRef, component: Label, history: HistoryService) -> None:
    draw_component_fields(ref, component, history)
