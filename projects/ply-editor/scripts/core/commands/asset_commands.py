"""Commands for image/spritesheet asset metadata and grid mutations."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from scripts.core.command import Command
from scripts.core.engine_port import SceneAccess
from scripts.core.models.asset_document import GridParams, ImageDocument
from scripts.core.models.texture_params import TextureParams

__all__ = (
    "ApplyTexturePropertyCommand",
    "SetAssetDisplayNameCommand",
    "SetAssetIdCommand",
    "SetAssetTypeCommand",
    "SetGridCommand",
)


@dataclass
class SetAssetDisplayNameCommand(Command):
    """Change an image document's display name."""

    doc: ImageDocument
    old_name: str | None
    new_name: str
    label: str = "Set Asset Name"

    def execute(self, scene: SceneAccess) -> None:
        _ = scene
        self.doc.asset_name = self.new_name.strip() or self.doc.asset_name
        self.doc.mark_dirty()

    def undo(self, scene: SceneAccess) -> None:
        _ = scene
        self.doc.asset_name = self.old_name
        self.doc.mark_dirty()

    def merge(self, newer: Command) -> bool:
        if (
            not isinstance(newer, SetAssetDisplayNameCommand)
            or newer.doc is not self.doc
        ):
            return False
        self.new_name = newer.new_name
        return True


@dataclass
class SetAssetTypeCommand(Command):
    """Switch an image document between ``image`` and ``spritesheet``."""

    doc: ImageDocument
    old_type: Literal["image", "spritesheet"]
    new_type: Literal["image", "spritesheet"]
    label: str = "Set Asset Type"

    def execute(self, scene: SceneAccess) -> None:
        _ = scene
        self.doc.set_asset_type(self.new_type)

    def undo(self, scene: SceneAccess) -> None:
        _ = scene
        self.doc.set_asset_type(self.old_type)


@dataclass
class SetGridCommand(Command):
    """Replace an image document's grid parameters."""

    doc: ImageDocument
    old_grid: GridParams
    new_grid: GridParams
    label: str = "Set Grid"

    def execute(self, scene: SceneAccess) -> None:
        _ = scene
        self.doc.set_grid(self.new_grid)

    def undo(self, scene: SceneAccess) -> None:
        _ = scene
        self.doc.set_grid(self.old_grid)

    def merge(self, newer: Command) -> bool:
        if not isinstance(newer, SetGridCommand) or newer.doc is not self.doc:
            return False
        self.new_grid = newer.new_grid
        return True


@dataclass
class SetAssetIdCommand(Command):
    """Rename an asset ID across both ``AssetService`` and ``ImageDocument``."""

    doc: ImageDocument
    old_id: str
    new_id: str
    rename_fn: Callable[[str, str], None]
    label: str = "Change Asset ID"

    def execute(self, scene: SceneAccess) -> None:
        _ = scene
        self.rename_fn(self.old_id, self.new_id)
        self.doc.asset_id = self.new_id
        self.doc.mark_dirty()

    def undo(self, scene: SceneAccess) -> None:
        _ = scene
        self.rename_fn(self.new_id, self.old_id)
        self.doc.asset_id = self.old_id
        self.doc.mark_dirty()


@dataclass
class ApplyTexturePropertyCommand(Command):
    """Commit updated ``TextureParams`` and reload the GPU texture handle."""

    doc: ImageDocument
    old_props: TextureParams
    new_props: TextureParams
    reload_fn: Callable[[str, TextureParams], Any]
    label: str = "Apply Texture Properties"

    def execute(self, scene: SceneAccess) -> None:
        _ = scene
        tex = self.reload_fn(self.doc.asset_id, self.new_props)
        self.doc.apply_texture_property(self.new_props, tex)

    def undo(self, scene: SceneAccess) -> None:
        _ = scene
        tex = self.reload_fn(self.doc.asset_id, self.old_props)
        self.doc.apply_texture_property(self.old_props, tex)
