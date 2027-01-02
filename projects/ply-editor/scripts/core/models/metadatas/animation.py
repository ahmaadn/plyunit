"""Editor-only metadata model for animation JSON files."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Final, Self

from scripts.core.models.asset_document import GridParams
from scripts.core.models.metadatas.base import (
    grid_params_from_metadata_dict,
    grid_params_to_metadata_dict,
)

__all__ = ("AnimationMetadata",)

_ANIMATION_DATA_KNOWN_KEYS: Final[frozenset[str]] = frozenset({
    "asset_grids",
})


@dataclass(slots=True)
class AnimationMetadata:
    """Editor-only metadata for a single animation JSON file."""

    asset_grids: dict[str, GridParams] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def is_empty(self) -> bool:
        return not self.asset_grids and not self.extra

    def clone(self) -> AnimationMetadata:
        return AnimationMetadata(
            asset_grids={
                aid: grid.with_updates(width=0, height=0)
                for aid, grid in self.asset_grids.items()
            },
            extra=dict(self.extra),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = dict(self.extra)
        out["asset_grids"] = {
            aid: grid_params_to_metadata_dict(self.asset_grids[aid])
            for aid in sorted(self.asset_grids)
        }
        return out

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> Self:
        asset_grids: dict[str, GridParams] = {}
        raw_grids = raw.get("asset_grids")
        if isinstance(raw_grids, dict):
            for aid, grid_raw in raw_grids.items():
                if isinstance(aid, str) and aid.strip() and isinstance(grid_raw, dict):
                    asset_grids[aid] = grid_params_from_metadata_dict(grid_raw)
        extra = {k: v for k, v in raw.items() if k not in _ANIMATION_DATA_KNOWN_KEYS}
        return cls(asset_grids=asset_grids, extra=extra)
