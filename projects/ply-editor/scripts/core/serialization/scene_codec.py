"""Scene serialization codec (skeleton matching REFACTOR.md)."""

from __future__ import annotations

from typing import Any

from scripts.core.serialization.versioning import CURRENT_VERSION, migrate_to_current

__all__ = ("decode_scene", "encode_scene")


def encode_scene(nodes: list[dict[str, Any]]) -> dict[str, Any]:
    """Serialize a list of node payloads with schema version header."""
    return {
        "version": CURRENT_VERSION,
        "nodes": list(nodes),
    }


def decode_scene(raw: dict[str, Any]) -> list[dict[str, Any]]:
    """Migrate and extract node payloads from a serialized scene dict."""
    migrated = migrate_to_current(raw)
    nodes = migrated.get("nodes")
    if not isinstance(nodes, list):
        return []
    return [dict(item) for item in nodes if isinstance(item, dict)]
