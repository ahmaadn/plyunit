"""Editor-only metadata model for image and spritesheet assets."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Final, Self

from scripts.core.models.asset_document import GridParams
from scripts.core.models.document import CameraState
from scripts.core.models.metadatas.base import (
    grid_params_from_metadata_dict,
    grid_params_to_metadata_dict,
)

__all__ = ("AssetMetadata",)

_ASSET_DATA_KNOWN_KEYS: Final[frozenset[str]] = frozenset({
    "camera",
    "grid",
    "show_grid",
    "show_region_labels",
    "selected_region_name",
})


@dataclass(slots=True)
class AssetMetadata:
    """Editor-only save state for a single image or spritesheet asset."""

    camera: CameraState | None = None
    grid: GridParams | None = None
    show_grid: bool = True
    show_region_labels: bool = True
    selected_region_name: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def is_empty(self) -> bool:
        return (
            self.camera is None
            and self.grid is None
            and self.show_grid is True
            and self.show_region_labels is True
            and self.selected_region_name is None
            and not self.extra
        )

    def clone(self) -> AssetMetadata:
        return AssetMetadata(
            camera=(
                CameraState(
                    x=self.camera.x,
                    y=self.camera.y,
                    zoom=self.camera.zoom,
                )
                if self.camera is not None
                else None
            ),
            grid=(
                self.grid.with_updates(width=0, height=0)
                if self.grid is not None
                else None
            ),
            show_grid=self.show_grid,
            show_region_labels=self.show_region_labels,
            selected_region_name=self.selected_region_name,
            extra=copy.deepcopy(self.extra),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = copy.deepcopy(self.extra)
        out.update({
            "camera": self.camera.to_dict() if self.camera is not None else None,
            "grid": (
                grid_params_to_metadata_dict(self.grid)
                if self.grid is not None
                else None
            ),
            "show_grid": self.show_grid,
            "show_region_labels": self.show_region_labels,
            "selected_region_name": self.selected_region_name,
        })
        return out

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> Self:
        out = cls()
        raw_camera = raw.get("camera")
        if isinstance(raw_camera, dict):
            out.camera = CameraState.from_dict(raw_camera)

        raw_grid = raw.get("grid")
        if isinstance(raw_grid, dict):
            out.grid = grid_params_from_metadata_dict(raw_grid)

        if "show_grid" in raw:
            out.show_grid = bool(raw["show_grid"])
        if "show_region_labels" in raw:
            out.show_region_labels = bool(raw["show_region_labels"])

        region_name = raw.get("selected_region_name")
        if isinstance(region_name, str) and region_name.strip():
            out.selected_region_name = region_name.strip()

        out.extra = {
            k: copy.deepcopy(v)
            for k, v in raw.items()
            if k not in _ASSET_DATA_KNOWN_KEYS
        }
        return out
