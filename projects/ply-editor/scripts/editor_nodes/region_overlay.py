"""Region move/resize overlay dispatching undoable commands via HistoryService."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

import plyunit
from plyunit.utils.math import contains
from scripts.core.commands.region_commands import (
    MoveRegionCommand,
    ResizeRegionCommand,
)
from scripts.core.limits import MIN_REGION_SIZE
from scripts.core.models.asset_document import ImageDocument

if TYPE_CHECKING:
    from plyunit.core.types import RectType
    from plyunit.services.input._types import CursorShape
    from scripts.editor_nodes.editor_camera import CameraCanvas2D
    from scripts.services.history_service import HistoryService
    from scripts.services.project_service import ProjectService

__all__ = ("CURSOR_BY_EDGE", "CURSOR_DEFAULT", "RegionOverlay")

CURSOR_DEFAULT: Final[CursorShape] = "arrow"
CURSOR_BY_EDGE: Final[dict[str, CursorShape]] = {
    "tl": "resize_nwse",
    "br": "resize_nwse",
    "tr": "resize_nesw",
    "bl": "resize_nesw",
    "l": "resize_ew",
    "r": "resize_ew",
    "t": "resize_ns",
    "b": "resize_ns",
}


class RegionOverlay(plyunit.ServiceUnit):
    """Handles interactive drag-move and edge-resize of the selected region.

    Every drag runs inside a ``HistoryService`` gesture so it collapses into
    a single undo/redo step and automatically marks the document dirty.
    """

    def __init__(self) -> None:
        super().__init__("RegionOverlay", tags={"service", "region_overlay"})
        self._is_holding_region: bool = False
        self._edge_selected: str | None = None
        self._cursor_active: bool = False
        self._start_rect: tuple[float, float, float, float] | None = None
        self._start_mouse: tuple[float, float] = (0.0, 0.0)
        self._handle_size: float = 2.0
        self.enabled: bool = True

        self.project: ProjectService | None = None
        self.history: HistoryService | None = None
        self.camera: CameraCanvas2D | None = None
        self.mouse: plyunit.Mouse | None = None

    def bind(
        self,
        *,
        project: ProjectService,
        history: HistoryService,
        camera: CameraCanvas2D,
        mouse: plyunit.Mouse,
    ) -> None:
        """Explicitly inject required editor dependencies."""
        self.project = project
        self.history = history
        self.camera = camera
        self.mouse = mouse

    @property
    def document(self) -> ImageDocument | None:
        if self.project is None:
            return None
        doc = self.project.workspace.active
        return doc if isinstance(doc, ImageDocument) else None

    def update(self, dt: float) -> None:
        _ = dt
        doc = self.document
        if doc is None or self.camera is None or self.mouse is None:
            return

        regions = doc.regions
        index = doc.selected_region

        hover_edge: str | None = None
        is_over_region = False
        mouse_pos = (0.0, 0.0)
        region: RectType = (0.0, 0.0, 0.0, 0.0)
        valid = 0 <= index < len(regions)

        if valid:
            region = regions[index].source_rect
            mouse_pos = self.camera.screen_to_world(*self.mouse.position)
            hover_edge = self._check_resize_handle(region, *mouse_pos)
            is_over_region = hover_edge is not None or contains(mouse_pos, region)

            if not self.enabled and self._start_rect is None:
                hover_edge = None
                is_over_region = False
        elif self._start_rect is not None:
            self._end_drag()

        if self.mouse.is_pressed("left") and is_over_region:
            x, y, w, h = region
            self._start_mouse = mouse_pos
            self._start_rect = (min(x, x + w), min(y, y + h), abs(w), abs(h))
            if hover_edge:
                self._edge_selected = hover_edge
            else:
                self._is_holding_region = True
            if self.history is not None:
                self.history.begin_gesture()
        elif not self.mouse.is_down("left") and self._start_rect is not None:
            self._end_drag()

        if valid and self._start_rect is not None and self.mouse.is_down("left"):
            dx = mouse_pos[0] - self._start_mouse[0]
            dy = mouse_pos[1] - self._start_mouse[1]
            start_rect = self._start_rect
            current_rect = tuple(float(v) for v in regions[index].source_rect)

            if self._edge_selected:
                next_rect = tuple(
                    float(v)
                    for v in self._compute_resized_rect(
                        start_rect, self._edge_selected, dx, dy
                    )
                )
                if next_rect != current_rect:
                    self._apply_command(
                        ResizeRegionCommand(doc, index, current_rect, next_rect)  # type: ignore[arg-type]
                    )
            elif self._is_holding_region:
                sx, sy, sw, sh = start_rect
                next_rect = (
                    float(round(sx + dx)),
                    float(round(sy + dy)),
                    float(round(sw)),
                    float(round(sh)),
                )
                if next_rect != current_rect:
                    self._apply_command(
                        MoveRegionCommand(doc, index, current_rect, next_rect)  # type: ignore[arg-type]
                    )

        active_edge = self._edge_selected or (
            None if self._is_holding_region else hover_edge
        )
        if active_edge:
            self.mouse.set_cursor(CURSOR_BY_EDGE[active_edge])
            self._cursor_active = True
        elif self._cursor_active:
            self.mouse.set_cursor(CURSOR_DEFAULT)
            self._cursor_active = False

    def _apply_command(self, cmd: MoveRegionCommand | ResizeRegionCommand) -> None:
        if self.history is not None:
            self.history.execute(cmd)
        else:
            cmd.doc.set_region_rect(cmd.index, cmd.new_rect)

    def _end_drag(self) -> None:
        self._is_holding_region = False
        self._edge_selected = None
        self._start_rect = None
        if self.history is not None and self.history.in_gesture:
            self.history.end_gesture()

    @staticmethod
    def _compute_resized_rect(
        start_rect: tuple[float, float, float, float],
        edge: str,
        dx: float,
        dy: float,
    ) -> tuple[int, int, int, int]:
        sx, sy, sw, sh = start_rect
        left, top, right, bottom = sx, sy, sx + sw, sy + sh
        if "l" in edge:
            left = min(left + dx, right - MIN_REGION_SIZE)
        if "r" in edge:
            right = max(right + dx, left + MIN_REGION_SIZE)
        if "t" in edge:
            top = min(top + dy, bottom - MIN_REGION_SIZE)
        if "b" in edge:
            bottom = max(bottom + dy, top + MIN_REGION_SIZE)
        return round(left), round(top), round(right - left), round(bottom - top)

    def _check_resize_handle(
        self, region: RectType, mx: float, my: float
    ) -> str | None:
        x, y, w, h = region
        if w < 0:
            x, w = x + w, -w
        if h < 0:
            y, h = y + h, -h
        left, top, right, bottom = x, y, x + w, y + h
        m = self._handle_size
        if not (left - m <= mx <= right + m and top - m <= my <= bottom + m):
            return None
        vertical = "t" if abs(my - top) <= m else "b" if abs(my - bottom) <= m else ""
        horizontal = "l" if abs(mx - left) <= m else "r" if abs(mx - right) <= m else ""
        return (vertical + horizontal) or None

    @property
    def is_interacting(self) -> bool:
        return self._edge_selected is not None or self._is_holding_region
