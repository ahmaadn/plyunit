"""Editor-only metadata model for tilemap JSON files."""

from __future__ import annotations

import contextlib
import copy
import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final, Literal, Self

from scripts.core import limits
from scripts.core.models.document import CameraState

if TYPE_CHECKING:
    from scripts.core.models.map_document import MapTool

__all__ = (
    "MAP_ASSETS_THUMB_DEFAULT",
    "MAP_ASSETS_THUMB_MAX",
    "MAP_ASSETS_THUMB_MIN",
    "GridToggles",
    "InspectorContext",
    "MapMetadata",
    "clamp_thumb_size",
)

InspectorContext = Literal["settings", "layer", "tile", "object"]

MAP_ASSETS_THUMB_MIN: Final[float] = 32.0
MAP_ASSETS_THUMB_MAX: Final[float] = 128.0
MAP_ASSETS_THUMB_DEFAULT: Final[float] = 52.0

_VALID_MAP_TOOLS: Final[frozenset[str]] = frozenset({
    "paint",
    "erase",
    "fill",
    "rect",
    "eyedropper",
    "select_tiles",
    "select_object",
})
_VALID_INSPECTOR_CONTEXTS: Final[frozenset[str]] = frozenset({
    "settings",
    "layer",
    "tile",
    "object",
})
_MAP_DATA_KNOWN_KEYS: Final[frozenset[str]] = frozenset({
    "camera",
    "grid",
    "active_layer",
    "active_tool",
    "snap_enabled",
    "physics_snap_px",
    "selected_tileset_gid",
    "inspector_context",
    "layer_ui",
    "map_assets_visible",
    "map_assets_thumb_size",
})


def clamp_thumb_size(value: object, default: float = MAP_ASSETS_THUMB_DEFAULT) -> float:
    """Parse and clamp ``map_assets_thumb_size`` into ``[32.0, 128.0]``."""
    if isinstance(value, bool):
        return default
    try:
        parsed = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return max(MAP_ASSETS_THUMB_MIN, min(MAP_ASSETS_THUMB_MAX, parsed))


@dataclass(slots=True)
class GridToggles:
    """Per-map canvas overlay visibility toggles."""

    tile: bool = True
    chunk: bool = True
    origin: bool = True
    collision: bool = False
    objects: bool = True

    def clone(self) -> GridToggles:
        return GridToggles(
            tile=self.tile,
            chunk=self.chunk,
            origin=self.origin,
            collision=self.collision,
            objects=self.objects,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "tile": self.tile,
            "chunk": self.chunk,
            "origin": self.origin,
            "collision": self.collision,
            "objects": self.objects,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        out = cls()
        for attr in ("tile", "chunk", "origin", "collision", "objects"):
            if attr in data:
                setattr(out, attr, bool(data[attr]))
        return out


@dataclass(slots=True)
class MapMetadata:
    """Editor-only save state for a single tilemap JSON file."""

    camera: CameraState | None = None
    grid: GridToggles = field(default_factory=GridToggles)
    active_layer: str = limits.LAYER_BASE
    active_tool: MapTool = "paint"
    snap_enabled: bool = True
    physics_snap_px: int = 1
    selected_tileset_gid: int = 0
    inspector_context: InspectorContext = "settings"
    layer_ui: dict[str, dict[str, Any]] = field(default_factory=dict)
    map_assets_visible: bool = True
    map_assets_thumb_size: float = MAP_ASSETS_THUMB_DEFAULT
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def is_empty(self) -> bool:
        return (
            self.camera is None
            and self.grid == GridToggles()
            and self.active_layer == limits.LAYER_BASE
            and self.active_tool == "paint"
            and self.snap_enabled is True
            and self.physics_snap_px == 1
            and self.selected_tileset_gid == 0
            and self.inspector_context == "settings"
            and not self.layer_ui
            and self.map_assets_visible is True
            and self.map_assets_thumb_size == MAP_ASSETS_THUMB_DEFAULT
            and not self.extra
        )

    def clone(self) -> MapMetadata:
        return MapMetadata(
            camera=(
                CameraState(
                    x=self.camera.x,
                    y=self.camera.y,
                    zoom=self.camera.zoom,
                )
                if self.camera is not None
                else None
            ),
            grid=self.grid.clone(),
            active_layer=self.active_layer,
            active_tool=self.active_tool,
            snap_enabled=self.snap_enabled,
            physics_snap_px=max(0, self.physics_snap_px),
            selected_tileset_gid=max(0, self.selected_tileset_gid),
            inspector_context=self.inspector_context,
            layer_ui=copy.deepcopy(self.layer_ui),
            map_assets_visible=self.map_assets_visible,
            map_assets_thumb_size=clamp_thumb_size(self.map_assets_thumb_size),
            extra=copy.deepcopy(self.extra),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = copy.deepcopy(self.extra)
        out.update({
            "camera": self.camera.to_dict() if self.camera is not None else None,
            "grid": self.grid.to_dict(),
            "active_layer": self.active_layer,
            "active_tool": self.active_tool,
            "snap_enabled": self.snap_enabled,
            "physics_snap_px": max(0, self.physics_snap_px),
            "selected_tileset_gid": max(0, self.selected_tileset_gid),
            "inspector_context": self.inspector_context,
            "layer_ui": copy.deepcopy(self.layer_ui),
            "map_assets_visible": self.map_assets_visible,
            "map_assets_thumb_size": clamp_thumb_size(self.map_assets_thumb_size),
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
            out.grid = GridToggles.from_dict(raw_grid)

        layer = raw.get("active_layer")
        if isinstance(layer, str) and layer.strip():
            out.active_layer = layer.strip()

        tool = raw.get("active_tool")
        if isinstance(tool, str) and tool in _VALID_MAP_TOOLS:
            out.active_tool = tool  # type: ignore[assignment]

        if "snap_enabled" in raw:
            out.snap_enabled = bool(raw["snap_enabled"])

        with contextlib.suppress(TypeError, ValueError):
            if "physics_snap_px" in raw and not isinstance(
                raw["physics_snap_px"], bool
            ):
                out.physics_snap_px = max(0, int(raw["physics_snap_px"]))

        with contextlib.suppress(TypeError, ValueError):
            if "selected_tileset_gid" in raw and not isinstance(
                raw["selected_tileset_gid"], bool
            ):
                out.selected_tileset_gid = max(0, int(raw["selected_tileset_gid"]))

        ctx = raw.get("inspector_context")
        if isinstance(ctx, str) and ctx in _VALID_INSPECTOR_CONTEXTS:
            out.inspector_context = ctx  # type: ignore[assignment]

        raw_layer_ui = raw.get("layer_ui")
        if isinstance(raw_layer_ui, dict):
            out.layer_ui = {
                k: copy.deepcopy(v)
                for k, v in raw_layer_ui.items()
                if isinstance(k, str) and k.strip() and isinstance(v, dict)
            }

        if "map_assets_visible" in raw:
            out.map_assets_visible = bool(raw["map_assets_visible"])

        if "map_assets_thumb_size" in raw:
            out.map_assets_thumb_size = clamp_thumb_size(raw["map_assets_thumb_size"])

        out.extra = {
            k: copy.deepcopy(v) for k, v in raw.items() if k not in _MAP_DATA_KNOWN_KEYS
        }
        return out
