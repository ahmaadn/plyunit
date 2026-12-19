"""Schema-driven field row renderer with gesture coalescing."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from imgui_bundle import imgui

from scripts.core.commands.set_property import SetPropertyCommand
from scripts.core.node_ref import NodeRef
from scripts.core.schema import FieldSpec
from scripts.ui.inspectors.fields import field_drawer_for_spec

if TYPE_CHECKING:
    from scripts.services.history_service import HistoryService

__all__ = ("draw_field_row",)


def draw_field_row(
    ref: NodeRef,
    component: Any,
    spec: FieldSpec,
    history: HistoryService,
    *,
    asset_ids: Sequence[str] = (),
) -> None:
    """Draw one editable schema field and dispatch coalesced commands."""
    drawer = field_drawer_for_spec(spec)
    if drawer is None:
        return
    old_value = getattr(component, spec.name)
    imgui.push_id(spec.name)
    try:
        changed = False
        new_value: Any = old_value
        if spec.meta.kind in ("asset", "texture") and asset_ids:
            preview = str(old_value) if old_value else "(none)"
            if imgui.begin_combo(spec.label, preview):
                try:
                    none_selected = not old_value
                    clicked, _ = imgui.selectable("(none)", none_selected)
                    if clicked and old_value != "":
                        changed = True
                        new_value = ""
                    for aid in asset_ids:
                        imgui.push_id(aid)
                        try:
                            is_sel = aid == old_value
                            clicked, _ = imgui.selectable(aid, is_sel)
                            if clicked and aid != old_value:
                                changed = True
                                new_value = aid
                            if is_sel:
                                imgui.set_item_default_focus()
                        finally:
                            imgui.pop_id()
                finally:
                    imgui.end_combo()
        else:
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
