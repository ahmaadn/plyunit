"""Scene serialization codec for versioned map/scene JSON and clipboard subtrees."""

from __future__ import annotations

from typing import Any

from scripts.core.models.scene_components import decode_component, encode_component
from scripts.core.serialization.versioning import CURRENT_VERSION, migrate_to_current

__all__ = (
    "decode_node_subtree",
    "decode_scene",
    "encode_node_subtree",
    "encode_scene",
    "sanitize_node_payload",
)


def sanitize_node_payload(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize a serialized node dictionary while preserving extra fields."""
    node = dict(raw)
    if "components" in node:
        raw_comps = node.get("components")
        if isinstance(raw_comps, list):
            comps_out: list[dict[str, Any]] = []
            for item in raw_comps:
                if not isinstance(item, dict):
                    continue
                decoded = decode_component(item)
                if decoded is not None:
                    comps_out.append(encode_component(decoded))
                else:
                    comps_out.append(dict(item))
            node["components"] = comps_out
        else:
            node["components"] = []
    return node


def encode_scene(nodes: list[dict[str, Any]]) -> dict[str, Any]:
    """Serialize a list of node payloads with schema version header."""
    return {
        "version": CURRENT_VERSION,
        "nodes": [sanitize_node_payload(node) for node in nodes],
    }


def decode_scene(raw: dict[str, Any]) -> list[dict[str, Any]]:
    """Migrate and extract node payloads from a serialized scene dict."""
    migrated = migrate_to_current(raw)
    nodes = migrated.get("nodes")
    if not isinstance(nodes, list):
        return []
    return [sanitize_node_payload(item) for item in nodes if isinstance(item, dict)]


def encode_node_subtree(
    nodes: list[dict[str, Any]],
) -> dict[str, Any]:
    """Wrap an exported subtree payload for clipboard copy/paste/duplicate."""
    return {
        "version": CURRENT_VERSION,
        "format": "ply_editor_subtree",
        "nodes": [sanitize_node_payload(node) for node in nodes],
    }


def decode_node_subtree(
    payload: dict[str, Any],
) -> list[dict[str, Any]]:
    """Validate and extract node dictionaries from a clipboard subtree payload."""
    migrated = migrate_to_current(payload)
    nodes = migrated.get("nodes")
    if not isinstance(nodes, list):
        return []
    return [sanitize_node_payload(item) for item in nodes if isinstance(item, dict)]
