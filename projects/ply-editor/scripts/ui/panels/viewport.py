"""Map viewport toolbar overlay panel registered via ``@register_panel``."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.models.map_document import MapDocument, MapTool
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

_TOOL_DEFS: tuple[tuple[MapTool, str, str, str], ...] = (
    ("paint", icons.BRUSH, "Paint", "Paint tiles (B) | Right-click erases"),
    ("erase", icons.ERASER, "Erase", "Erase tiles (E)"),
    ("fill", icons.FILL, "Fill", "Flood fill region (G)"),
    ("rect", icons.RECT, "Rect", "Fill rectangle (R)"),
    ("eyedropper", icons.EYEDROPPER, "Pick", "Pick tile GID (I)"),
    ("select_tiles", icons.MARQUEE, "Marquee", "Select tile rect (M)"),
    ("select_object", icons.POINTER, "Object", "Select / Move objects (V)"),
)


@register_panel("viewport")
class ViewportPanel(DockPanel):
    """Overlay toolbar controls for ``MapDocument`` tilemap editing."""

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

        # Tool palette buttons
        active_tool = (
            self._editor_state.active_tool
            if self._editor_state is not None
            else "paint"
        )
        for tool_id, icon, label, tip in _TOOL_DEFS:
            is_active = active_tool == tool_id
            if widgets.toggle_icon_button(
                is_active,
                icon_active=icon,
                icon_inactive=icon,
                label_active=label,
                label_inactive=label,
                id_suffix=f"map_tool_{tool_id}",
                tooltip_active=f"{tip} (active)",
                tooltip_inactive=tip,
                transparent=not is_active,
            ):
                if self._editor_state is not None:
                    self._editor_state.active_tool = tool_id
                self._bus.publish(events.MAP_TOOL_CHANGED, tool_id)
            imgui.same_line()

        imgui.text_disabled("|")
        imgui.same_line()

        # Fit / 1:1
        if widgets.button("Fit", tooltip="Fit map in viewport (F)"):
            self._bus.publish(events.MAP_FIT_REQUESTED)
        imgui.same_line()
        if widgets.button("1:1", tooltip="Zoom to 100% (1)"):
            self._bus.publish(events.MAP_ZOOM_ACTUAL_REQUESTED)
        imgui.same_line()

        # Grid toggles persisted in project.editor.grid
        grid = self._project.editor.grid
        grid_items = (
            ("tile", icons.GRID, "Tile grid"),
            ("chunk", icons.CHECKERBOARD, "Chunk grid"),
            ("origin", icons.ORIGIN, "Origin axes"),
            ("collision", icons.SHIELD, "Collision overlay"),
            ("objects", icons.CUBE, "Objects overlay"),
        )
        for field_name, icon, tip in grid_items:
            enabled = bool(getattr(grid, field_name))
            if widgets.toggle_icon_button(
                enabled,
                icon_active=icon,
                icon_inactive=icon,
                id_suffix=f"map_grid_{field_name}",
                tooltip_active=f"{tip}: ON",
                tooltip_inactive=f"{tip}: OFF",
                transparent=not enabled,
            ):
                setattr(grid, field_name, not enabled)
                self._bus.publish(events.MAP_GRID_TOGGLED, field_name, not enabled)
            imgui.same_line()

        snap_enabled = (
            self._editor_state.snap_enabled if self._editor_state is not None else False
        )
        if (
            widgets.button(
                "Snap" if snap_enabled else "Free",
                tooltip="Toggle object grid snapping",
            )
            and self._editor_state is not None
        ):
            self._editor_state.snap_enabled = not self._editor_state.snap_enabled
        imgui.same_line()

        imgui.text_disabled(icons.INFO)
        if imgui.is_item_hovered():
            imgui.set_tooltip(
                "B: Paint | E: Erase | G: Fill | R: Rect\n"
                "I: Eyedropper | M: Marquee | V: Object\n"
                "Middle mouse or Space+drag: Pan | Scroll: Zoom\n"
                "F: Fit map | 1: 100% | Ctrl+C/X/V/D | Del | Ctrl+Z/Y/S"
            )
