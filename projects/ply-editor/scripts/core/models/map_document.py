"""Map / scene document model persisted via ``scene_codec``."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from scripts.core.models.document import Document, DocumentKind
from scripts.core.serialization.json_io import read_json_safe, write_json_atomic
from scripts.core.serialization.scene_codec import decode_scene, encode_scene

__all__ = ("GizmoMode", "MapDocument")

GizmoMode = Literal["translate", "resize"]


@dataclass(slots=True, kw_only=True)
class MapDocument(Document):
    """Editable scene/map document backed by a versioned JSON node list."""

    file_path: Path | None = None
    nodes_snapshot: list[dict[str, Any]] = field(default_factory=list)
    grid_visible: bool = True
    grid_cell_size: int = 16
    active_gizmo: GizmoMode = "translate"
    error_message: str | None = None

    @property
    def path(self) -> Path | None:
        return self.file_path

    @property
    def title(self) -> str:
        if self.file_path is not None:
            return self.file_path.name
        return "Untitled Map"

    def to_dict(self) -> dict[str, Any]:
        """Serialize the document nodes with the current scene version header."""
        return encode_scene(self.nodes_snapshot)

    @classmethod
    def new_empty(cls, path: Path | None = None) -> MapDocument:
        """Create a new empty map document."""
        return cls(
            kind=DocumentKind.MAP,
            file_path=path.resolve() if path is not None else None,
            nodes_snapshot=[],
        )

    @classmethod
    def load_from_file(cls, path: Path) -> MapDocument:
        """Load and migrate a map/scene JSON file from disk."""
        resolved = path.resolve()
        raw = read_json_safe(resolved)
        if raw is None:
            raise ValueError(f"Failed to read map JSON: {resolved}")
        nodes = decode_scene(raw)
        return cls(
            kind=DocumentKind.MAP,
            file_path=resolved,
            nodes_snapshot=nodes,
        )

    def save(self, path: Path | None = None) -> Path:
        """Atomically persist the scene document to disk."""
        target = path or self.file_path
        if target is None:
            raise ValueError("Map document has no save path")
        resolved = target.resolve()
        if not write_json_atomic(resolved, self.to_dict()):
            raise OSError(f"Failed to write map file: {resolved}")
        self.file_path = resolved
        self.is_dirty = False
        return resolved
