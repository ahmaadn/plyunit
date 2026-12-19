"""Map viewport toolbar overlay panel registered via ``@register_panel``."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.models.map_document import MapDocument
from scripts.ui import widgets
from scripts.ui.framework import icons
from scripts.ui.framework.registry import register_panel
from scripts.ui.panels.base import DockPanel

if TYPE_CHECKING:
    import plyunit
    from scripts.core.engine_port import ServiceLocator
    from scripts.services.editor_state_service import EditorStateService
    from scripts.services.project_service import ProjectService

__all__ = ("ViewportPanel",)


@register_panel("viewport")
class ViewportPanel(DockPanel):
    """Overlay toolbar controls for ``MapDocument`` scene editing."""

    title: ClassVar[str] = "Viewport"

    def __init__(self, services: ServiceLocator) -> None:
        super().__init__(services)
        self._project: ProjectService | None = None
        self._bus: plyunit.EventBus | None = None
        self._editor_state: EditorStateService | None = None

    def bind(
        self,
        *,
        project: ProjectService,
        bus: plyunit.EventBus,
        editor_state: EditorStateService | None = None,
    ) -> None:
        self._project = project
        self._bus = bus
        self._editor_state = editor_state

    def draw_content(self) -> None:
        if self._project is None or self._bus is None:
            return
        doc = self._project.workspace.active
        if not isinstance(doc, MapDocument):
            return

        if widgets.button("Fit", tooltip="Fit scene in viewport (F)"):
            self._bus.publish(events.SCENE_FIT_REQUESTED)
        imgui.same_line()
        if widgets.button("1:1", tooltip="Zoom to 100%"):
            self._bus.publish(events.SCENE_ZOOM_ACTUAL_REQUESTED)
        imgui.same_line()

        if widgets.toggle_icon_button(
            doc.grid_visible,
            icon_active=icons.CHECKERBOARD,
            icon_inactive=icons.CHECKERBOARD,
            id_suffix="map_vp_grid",
            tooltip_active="Grid: ON (G)",
            tooltip_inactive="Grid: OFF (G)",
        ):
            doc.grid_visible = not doc.grid_visible
        imgui.same_line()

        snap_enabled = (
            self._editor_state.snap_enabled if self._editor_state is not None else False
        )
        if (
            widgets.button(
                "Snap: ON" if snap_enabled else "Snap: OFF",
                tooltip="Toggle grid snapping",
            )
            and self._editor_state is not None
        ):
            self._editor_state.snap_enabled = not self._editor_state.snap_enabled
        imgui.same_line()

        is_move = doc.active_gizmo == "translate"
        if widgets.toggle_icon_button(
            is_move,
            icon_active=icons.CROSSHAIR,
            icon_inactive=icons.CROSSHAIR,
            label_active="Move",
            label_inactive="Move",
            id_suffix="map_vp_move",
            tooltip_active="Translate gizmo (active, W)",
            tooltip_inactive="Switch to Translate gizmo (W)",
            transparent=not is_move,
        ):
            doc.active_gizmo = "translate"
        imgui.same_line()

        is_resize = doc.active_gizmo == "resize"
        if widgets.toggle_icon_button(
            is_resize,
            icon_active=icons.EDIT,
            icon_inactive=icons.EDIT,
            label_active="Resize",
            label_inactive="Resize",
            id_suffix="map_vp_resize",
            tooltip_active="Resize gizmo (active, R)",
            tooltip_inactive="Switch to Resize gizmo (R)",
            transparent=not is_resize,
        ):
            doc.active_gizmo = "resize"
        imgui.same_line()

        imgui.text_disabled(icons.INFO)
        if imgui.is_item_hovered():
            imgui.set_tooltip(
                "Left click: select node\n"
                "Drag gizmo: move / resize (1 undo step)\n"
                "Middle mouse or Space + drag: pan\n"
                "Scroll: zoom\n"
                "W: Move | R: Resize | G: Grid\n"
                "Ctrl+C / V / D | Del | Ctrl+Z / Y"
            )
