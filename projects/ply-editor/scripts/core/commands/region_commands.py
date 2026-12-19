"""Commands for spritesheet region mutations with gesture coalescing."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from scripts.core.command import Command
from scripts.core.engine_port import SceneAccess
from scripts.core.models.asset_document import ImageDocument

__all__ = (
    "AddRegionCommand",
    "MoveRegionCommand",
    "RemoveRegionCommand",
    "RenameRegionCommand",
    "ResizeRegionCommand",
)

Rect4f = tuple[float, float, float, float]


@dataclass
class MoveRegionCommand(Command):
    """Move a spritesheet region to a new ``source_rect``."""

    doc: ImageDocument
    index: int
    old_rect: Rect4f
    new_rect: Rect4f
    label: str = "Move Region"

    def execute(self, scene: SceneAccess) -> None:
        _ = scene
        self.doc.set_region_rect(self.index, self.new_rect)

    def undo(self, scene: SceneAccess) -> None:
        _ = scene
        self.doc.set_region_rect(self.index, self.old_rect)

    def merge(self, newer: Command) -> bool:
        if not isinstance(newer, MoveRegionCommand):
            return False
        if newer.doc is not self.doc or newer.index != self.index:
            return False
        self.new_rect = newer.new_rect
        return True


@dataclass
class ResizeRegionCommand(Command):
    """Resize a spritesheet region to a new ``source_rect``."""

    doc: ImageDocument
    index: int
    old_rect: Rect4f
    new_rect: Rect4f
    label: str = "Resize Region"

    def execute(self, scene: SceneAccess) -> None:
        _ = scene
        self.doc.set_region_rect(self.index, self.new_rect)

    def undo(self, scene: SceneAccess) -> None:
        _ = scene
        self.doc.set_region_rect(self.index, self.old_rect)

    def merge(self, newer: Command) -> bool:
        if not isinstance(newer, ResizeRegionCommand):
            return False
        if newer.doc is not self.doc or newer.index != self.index:
            return False
        self.new_rect = newer.new_rect
        return True


@dataclass
class RenameRegionCommand(Command):
    """Rename a spritesheet region."""

    doc: ImageDocument
    index: int
    old_name: str
    new_name: str
    label: str = "Rename Region"

    def execute(self, scene: SceneAccess) -> None:
        _ = scene
        self.doc.rename_region(self.index, self.new_name)

    def undo(self, scene: SceneAccess) -> None:
        _ = scene
        self.doc.rename_region(self.index, self.old_name)


@dataclass
class RemoveRegionCommand(Command):
    """Remove a spritesheet region and restore it on undo."""

    doc: ImageDocument
    index: int
    label: str = "Remove Region"
    _removed: Any = field(default=None, init=False)
    _prev_selected: int = field(default=-1, init=False)

    def execute(self, scene: SceneAccess) -> None:
        _ = scene
        self._prev_selected = self.doc.selected_region
        self._removed = self.doc.remove_region(self.index)
        if self._removed is None:
            return
        if self.doc.selected_region == self.index:
            self.doc.selected_region = -1
        elif self.doc.selected_region > self.index:
            self.doc.selected_region -= 1

    def undo(self, scene: SceneAccess) -> None:
        _ = scene
        if self._removed is None:
            return
        self.doc.insert_region(self.index, self._removed)
        self.doc.selected_region = self._prev_selected


@dataclass
class AddRegionCommand(Command):
    """Add a spritesheet region derived from a grid cell."""

    doc: ImageDocument
    col: int
    row: int
    label: str = "Add Region"
    created_index: int = field(default=-1, init=False)
    _prev_asset_type: str = field(default="image", init=False)
    _prev_selected: int = field(default=-1, init=False)

    def execute(self, scene: SceneAccess) -> None:
        _ = scene
        self._prev_asset_type = self.doc.asset_type
        self._prev_selected = self.doc.selected_region
        before = len(self.doc.regions)
        idx = self.doc.add_region_at_cell(self.col, self.row)
        self.created_index = idx if len(self.doc.regions) > before else -1
        self.doc.selected_region = idx

    def undo(self, scene: SceneAccess) -> None:
        _ = scene
        if self.created_index < 0:
            return
        self.doc.remove_region(self.created_index)
        self.doc.asset_type = (
            "spritesheet" if self._prev_asset_type == "spritesheet" else "image"
        )
        self.doc.selected_region = self._prev_selected
