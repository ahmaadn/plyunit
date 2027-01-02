"""Pure editor metadata models persisted under ``.ply-editor/metadata/``."""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Final, Literal, Self

from scripts.core import limits
from scripts.core.models.asset_document import GridParams

__all__ = (
    "METADATA_KIND_DIRS",
    "AnimationMetadata",
    "MetadataEnvelope",
    "MetadataKind",
    "grid_params_from_metadata_dict",
    "grid_params_to_metadata_dict",
    "metadata_file_path",
    "resolve_target_key",
)

MetadataKind = Literal["animation", "asset", "map"]

METADATA_KIND_DIRS: Final[dict[MetadataKind, str]] = {
    "animation": limits.METADATA_ANIMATIONS_DIR_NAME,
    "asset": "assets",
    "map": "maps",
}

_ENVELOPE_KNOWN_KEYS: Final[frozenset[str]] = frozenset({
    "schema_version",
    "kind",
    "target",
    "data",
})

_ANIMATION_DATA_KNOWN_KEYS: Final[frozenset[str]] = frozenset({
    "asset_grids",
})


def grid_params_to_metadata_dict(grid: GridParams) -> dict[str, Any]:
    """Serialize persistent ``GridParams`` fields (omitting runtime width/height)."""
    return {
        "cell_width": max(1, grid.cell_width),
        "cell_height": max(1, grid.cell_height),
        "offset_x": grid.offset_x,
        "offset_y": grid.offset_y,
        "spacing_x": max(0, grid.spacing_x),
        "spacing_y": max(0, grid.spacing_y),
        "margin_x": max(0, grid.margin_x),
        "margin_y": max(0, grid.margin_y),
        "snap": grid.snap,
    }


def grid_params_from_metadata_dict(raw: Any) -> GridParams:
    """Deserialize persistent ``GridParams`` fields from metadata JSON."""
    return GridParams.from_dict(raw)


@dataclass(slots=True)
class MetadataEnvelope:
    """Shared JSON envelope for all files under ``.ply-editor/metadata/``."""

    kind: MetadataKind
    target: str
    data: dict[str, Any] = field(default_factory=dict)
    schema_version: int = limits.METADATA_SCHEMA_VERSION
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = dict(self.extra)
        out.update({
            "schema_version": self.schema_version,
            "kind": self.kind,
            "target": self.target,
            "data": dict(self.data),
        })
        return out

    @classmethod
    def from_dict(
        cls,
        raw: dict[str, Any],
        *,
        expected_kind: MetadataKind,
        fallback_target: str = "",
    ) -> Self:
        schema_version = limits.METADATA_SCHEMA_VERSION
        with contextlib.suppress(TypeError, ValueError):
            schema_version = max(1, int(raw.get("schema_version", schema_version)))

        raw_kind = raw.get("kind")
        kind: MetadataKind = (
            raw_kind if raw_kind in ("animation", "asset", "map") else expected_kind
        )

        raw_target = raw.get("target")
        target = (
            raw_target.replace("\\", "/")
            if isinstance(raw_target, str) and raw_target.strip()
            else fallback_target
        )

        raw_data = raw.get("data")
        data = dict(raw_data) if isinstance(raw_data, dict) else {}
        extra = {k: v for k, v in raw.items() if k not in _ENVELOPE_KNOWN_KEYS}
        return cls(
            kind=kind,
            target=target,
            data=data,
            schema_version=schema_version,
            extra=extra,
        )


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


def resolve_target_key(file_path: Path, project_root: Path) -> str | None:
    """Return a project-relative POSIX path key, or ``None`` if outside project."""
    try:
        resolved_root = project_root.resolve()
        resolved_file = file_path.resolve()
    except OSError:
        return None
    if not resolved_file.is_relative_to(resolved_root):
        return None
    rel = resolved_file.relative_to(resolved_root).as_posix()
    return rel if rel and rel != "." else None


def metadata_file_path(
    project_dir: Path,
    kind: MetadataKind,
    target_rel_posix: str,
) -> Path | None:
    """Resolve ``<project_dir>/metadata/<kind_dir>/<target_rel_posix>`` safely."""
    normalized = target_rel_posix.replace("\\", "/").strip()
    if not normalized:
        return None
    posix = PurePosixPath(normalized)
    if posix.is_absolute() or ".." in posix.parts:
        return None
    # Reject Windows drive-prefixed paths such as "C:/foo".
    if posix.parts and ":" in posix.parts[0]:
        return None

    kind_root = (
        project_dir / limits.METADATA_DIR_NAME / METADATA_KIND_DIRS[kind]
    ).resolve()
    candidate = (kind_root / Path(*posix.parts)).resolve()
    if not candidate.is_relative_to(kind_root) or candidate == kind_root:
        return None
    return candidate
