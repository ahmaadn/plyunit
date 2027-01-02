"""Pure image and spritesheet document model (zero plyunit/raylib imports)."""

from __future__ import annotations

import contextlib
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

from scripts.core.models.document import Document
from scripts.core.models.texture_params import TextureParams
from scripts.core.serialization.json_io import write_json_atomic

__all__ = ("GridParams", "ImageDocument")


@dataclass(slots=True)
class GridParams:
    """Grid parameters for assisting region selection on spritesheets."""

    cell_width: int = 16
    cell_height: int = 16
    offset_x: int = 0
    offset_y: int = 0
    spacing_x: int = 0
    spacing_y: int = 0
    margin_x: int = 0
    margin_y: int = 0
    snap: bool = True
    width: int = 0
    height: int = 0

    @property
    def step_x(self) -> int:
        return max(1, self.cell_width + self.spacing_x)

    @property
    def step_y(self) -> int:
        return max(1, self.cell_height + self.spacing_y)

    @property
    def eff_offset_x(self) -> int:
        return (self.offset_x % self.step_x + self.step_x) % self.step_x

    @property
    def eff_offset_y(self) -> int:
        return (self.offset_y % self.step_y + self.step_y) % self.step_y

    def with_updates(
        self,
        *,
        cell_width: int | None = None,
        cell_height: int | None = None,
        offset_x: int | None = None,
        offset_y: int | None = None,
        spacing_x: int | None = None,
        spacing_y: int | None = None,
        margin_x: int | None = None,
        margin_y: int | None = None,
        snap: bool | None = None,
        width: int | None = None,
        height: int | None = None,
    ) -> GridParams:
        """Return a new ``GridParams`` with the provided explicit fields replaced."""
        return GridParams(
            cell_width=self.cell_width if cell_width is None else cell_width,
            cell_height=self.cell_height if cell_height is None else cell_height,
            offset_x=self.offset_x if offset_x is None else offset_x,
            offset_y=self.offset_y if offset_y is None else offset_y,
            spacing_x=self.spacing_x if spacing_x is None else spacing_x,
            spacing_y=self.spacing_y if spacing_y is None else spacing_y,
            margin_x=self.margin_x if margin_x is None else margin_x,
            margin_y=self.margin_y if margin_y is None else margin_y,
            snap=self.snap if snap is None else snap,
            width=self.width if width is None else width,
            height=self.height if height is None else height,
        )

    def cell_at(self, x: float, y: float) -> tuple[int, int] | None:
        rel_x = x - self.margin_x - self.eff_offset_x
        rel_y = y - self.margin_y - self.eff_offset_y
        if rel_x < 0 or rel_y < 0:
            return None

        col = int(rel_x // self.step_x)
        row = int(rel_y // self.step_y)

        in_cell_x = (rel_x % self.step_x) < self.cell_width
        in_cell_y = (rel_y % self.step_y) < self.cell_height
        is_on_cell = in_cell_x and in_cell_y

        cell_start_x = self.margin_x + self.eff_offset_x + (col * self.step_x)
        cell_end_x = cell_start_x + self.cell_width
        cell_start_y = self.margin_y + self.eff_offset_y + (row * self.step_y)
        cell_end_y = cell_start_y + self.cell_height

        is_full_x = (cell_start_x >= self.margin_x) and (
            cell_end_x <= self.width - self.margin_x
        )
        is_full_y = (cell_start_y >= self.margin_y) and (
            cell_end_y <= self.height - self.margin_y
        )
        if is_on_cell and is_full_x and is_full_y:
            return col, row
        return None

    def cell_rect(self, col: int, row: int) -> tuple[float, float, float, float]:
        return (
            float(self.margin_x + self.eff_offset_x + col * self.step_x),
            float(self.margin_y + self.eff_offset_y + row * self.step_y),
            float(self.cell_width),
            float(self.cell_height),
        )

    def snap_value(self, value: float, *, axis: str) -> float:
        if not self.snap:
            return value
        if axis == "x":
            origin, step = self.margin_x + self.offset_x, self.step_x
        else:
            origin, step = self.margin_y + self.offset_y, self.step_y
        return origin + round((value - origin) / step) * step

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> GridParams:
        if not isinstance(data, dict):
            return cls()

        defaults = cls()
        cell_width = defaults.cell_width
        cell_height = defaults.cell_height
        offset_x = defaults.offset_x
        offset_y = defaults.offset_y
        spacing_x = defaults.spacing_x
        spacing_y = defaults.spacing_y
        margin_x = defaults.margin_x
        margin_y = defaults.margin_y

        def _parse_int(
            keys: tuple[str, ...], fallback: int, *, allow_negative: bool = False
        ) -> int:
            for key in keys:
                if key in data:
                    with contextlib.suppress(TypeError, ValueError):
                        val = int(data[key])
                        return val if allow_negative else max(0, val)
            return fallback

        cell_width = max(1, _parse_int(("cell_width", "frame_width"), cell_width))
        cell_height = max(1, _parse_int(("cell_height", "frame_height"), cell_height))
        offset_x = _parse_int(("offset_x",), offset_x, allow_negative=True)
        offset_y = _parse_int(("offset_y",), offset_y, allow_negative=True)
        spacing_x = _parse_int(("spacing_x",), spacing_x)
        spacing_y = _parse_int(("spacing_y",), spacing_y)
        margin_x = _parse_int(("margin_x",), margin_x)
        margin_y = _parse_int(("margin_y",), margin_y)
        snap = bool(data["snap"]) if "snap" in data else defaults.snap

        return cls(
            cell_width=cell_width,
            cell_height=cell_height,
            offset_x=offset_x,
            offset_y=offset_y,
            spacing_x=spacing_x,
            spacing_y=spacing_y,
            margin_x=margin_x,
            margin_y=margin_y,
            snap=snap,
        )


@dataclass(slots=True, kw_only=True)
class ImageDocument(Document):
    """An open image or spritesheet, including its regions and grid."""

    asset_id: str
    image_path: Path
    texture_property: TextureParams
    asset_name: str | None = None
    asset_type: Literal["image", "spritesheet"] = field(default="image")
    config_path: Path | None = None

    grid: GridParams = field(default_factory=GridParams)
    _regions: list[Any] = field(default_factory=list)
    _texture_data: Any = field(default=None, init=False)

    selected_region: int = field(default=-1, init=False)
    show_grid: bool = field(default=True, init=False)
    show_region_labels: bool = field(default=True, init=False)
    error_message: str | None = field(init=False, default=None)

    def bind_textures(self, texture_data: Any, regions: list[Any]) -> None:
        """Attach runtime texture handles supplied by ``AssetService``."""
        self._texture_data = texture_data
        self._regions = list(regions)
        size = self.image_size()
        if size is not None:
            self.grid.width, self.grid.height = int(size[0]), int(size[1])

    @property
    def texture_data(self) -> Any:
        return self._texture_data

    @property
    def is_spritesheet(self) -> bool:
        return self.asset_type == "spritesheet"

    @property
    def is_created(self) -> bool:
        return bool(self.config_path)

    @property
    def path(self) -> Path:
        return self.image_path

    @property
    def title(self) -> str:
        return self.path.name

    def _serialize_image_path(self, *, base_dir: Path | None) -> str:
        """Return ``image_path`` as a POSIX relative path when possible."""
        resolved_image = self.image_path.resolve()
        assert self.config_path is not None
        candidates: list[Path] = []
        if base_dir is not None:
            candidates.append(base_dir.resolve())
        candidates.append(self.config_path.resolve().parent)

        for root in candidates:
            if resolved_image.is_relative_to(root):
                return resolved_image.relative_to(root).as_posix()
        return self.image_path.as_posix()

    def save(self, path: Path | None = None, *, base_dir: Path | None = None) -> Path:
        """Write the image or spritesheet sidecar next to the image."""
        _ = path
        if not self.is_created:
            base_name = self.image_path.stem
            candidate = self.image_path.with_name(f"{base_name}.json")
            i = 1
            while candidate.exists():
                candidate = self.image_path.with_name(f"{base_name}({i}).json")
                i += 1
            self.config_path = candidate.absolute()

        assert self.config_path is not None
        payload: dict[str, Any] = {
            "id": self.asset_id,
            "type": self.asset_type,
            "image_path": self._serialize_image_path(base_dir=base_dir),
            "texture": self.texture_property.to_dict(),
        }
        if self.asset_type == "spritesheet":
            payload["regions"] = {
                region.texture_id: region.source_rect for region in self.regions
            }

        result = write_json_atomic(self.config_path, data=payload)
        self.is_dirty = not result
        if not result:
            self.error_message = f"Failed to save to {self.config_path!r}"
        return self.config_path

    @property
    def regions(self) -> list[Any]:
        return self._regions

    def region_at(self, x: float, y: float) -> int:
        for i in range(len(self.regions) - 1, -1, -1):
            rx, ry, rw, rh = self.regions[i].source_rect
            if rx <= x <= rx + rw and ry <= y <= ry + rh:
                return i
        return -1

    def set_asset_type(self, asset_type: Literal["image", "spritesheet"]) -> bool:
        if asset_type not in ("image", "spritesheet") or asset_type == self.asset_type:
            return False
        self.asset_type = asset_type
        self.mark_dirty()
        return True

    def set_grid(self, grid: GridParams) -> bool:
        if grid == self.grid:
            return False
        self.grid = grid
        self.mark_dirty()
        return True

    def update_grid(
        self,
        *,
        cell_width: int | None = None,
        cell_height: int | None = None,
        offset_x: int | None = None,
        offset_y: int | None = None,
        spacing_x: int | None = None,
        spacing_y: int | None = None,
        margin_x: int | None = None,
        margin_y: int | None = None,
        snap: bool | None = None,
        width: int | None = None,
        height: int | None = None,
    ) -> bool:
        """Update an explicit subset of grid parameters."""
        return self.set_grid(
            self.grid.with_updates(
                cell_width=cell_width,
                cell_height=cell_height,
                offset_x=offset_x,
                offset_y=offset_y,
                spacing_x=spacing_x,
                spacing_y=spacing_y,
                margin_x=margin_x,
                margin_y=margin_y,
                snap=snap,
                width=width,
                height=height,
            )
        )

    def add_region_at_cell(self, col: int, row: int) -> int:
        rect = self.grid.cell_rect(col, row)
        for i, region in enumerate(self.regions):
            if region.source_rect == rect:
                return i

        name = self.unique_region_name(f"{self.image_path.stem}_{col}_{row}")
        self.regions.append(
            self._texture_data.derive(
                texture_id=name,
                parent_id=self.asset_id,
                source_rect=rect,
            )
        )
        if not self.is_spritesheet:
            self.asset_type = "spritesheet"
        self.mark_dirty()
        return len(self.regions) - 1

    def set_region_rect(
        self, index: int, rect: tuple[float, float, float, float]
    ) -> bool:
        """Update the ``source_rect`` of the region at ``index``."""
        if not (0 <= index < len(self._regions)):
            return False
        region = self._regions[index]
        if tuple(region.source_rect) == tuple(rect):
            return False
        self._regions[index] = replace(region, source_rect=rect)
        self.mark_dirty()
        return True

    def insert_region(self, index: int, region: Any) -> None:
        """Insert a region back at ``index`` (used by undo)."""
        clamped = max(0, min(index, len(self._regions)))
        self._regions.insert(clamped, region)
        self.mark_dirty()

    def rename_region(self, index: int, new_name: str) -> bool:
        cleaned = new_name.strip()
        if not cleaned or not (0 <= index < len(self._regions)):
            return False
        if cleaned == self._regions[index].texture_id:
            return False
        if any(
            i != index and region.texture_id == cleaned
            for i, region in enumerate(self._regions)
        ):
            return False
        self._regions[index] = replace(self._regions[index], texture_id=cleaned)
        self.mark_dirty()
        return True

    def remove_region(self, index: int) -> Any | None:
        if not (0 <= index < len(self._regions)):
            return None
        removed = self._regions.pop(index)
        self.mark_dirty()
        return removed

    def unique_region_name(self, base: str) -> str:
        existing = {r.texture_id for r in self.regions}
        if base not in existing:
            return base
        index = 2
        while f"{base}_{index}" in existing:
            index += 1
        return f"{base}_{index}"

    def set_display_name(self, name: str) -> bool:
        cleaned = name.strip()
        if not cleaned or cleaned == self.asset_name:
            return False
        self.asset_name = cleaned
        self.mark_dirty()
        return True

    def apply_texture_property(
        self, texture_property: TextureParams, texture_data: Any
    ) -> None:
        self.texture_property = texture_property.copy()
        self._texture_data = texture_data
        self._regions = [
            texture_data.derive(
                texture_id=region.texture_id,
                parent_id=self.asset_id,
                source_rect=region.source_rect,
            )
            for region in self._regions
        ]
        size = self.image_size()
        if size is not None:
            self.grid.width, self.grid.height = int(size[0]), int(size[1])
        self.mark_dirty()

    def image_size(self) -> tuple[float, float] | None:
        if self._texture_data is None:
            return None
        try:
            (_x, _y, width, height) = self._texture_data.source_rect
            if width <= 0 or height <= 0:
                return None
            return float(width), float(height)
        except (KeyError, AttributeError, TypeError, ValueError):
            return None
