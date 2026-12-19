"""Schema-driven field row renderer with gesture coalescing."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from imgui_bundle import imgui

from scripts.core.commands.set_property import SetPropertyCommand
from scripts.core.node_ref import NodeRef
from scripts.core.schema import FieldSpec
from scripts.ui.inspectors.fields import field_drawer_for

if TYPE_CHECKING:
    from scripts.services.history_service import HistoryService

__all__ = ("draw_field_row",)


def draw_field_row(
    ref: NodeRef,
    component: Any,
    spec: FieldSpec,
    history: HistoryService,
) -> None:
    """Draw one editable schema field and dispatch coalesced commands."""
    drawer = field_drawer_for(spec.py_type)
    if drawer is None:
        return
    old_value = getattr(component, spec.name)
    imgui.push_id(spec.name)
    try:
        changed, new_value = drawer(spec.label, old_value, spec)
        if imgui.is_item_activated():
            history.begin_gesture()
        if changed:
            history.execute(
                SetPropertyCommand(
                    ref=ref,
                    component=type(component),
                    field=spec.name,
                    old=old_value,
                    new=new_value,
                    label=f"Set {spec.label}",
                )
            )
        if imgui.is_item_deactivated():
            history.end_gesture()
    finally:
        imgui.pop_id()
