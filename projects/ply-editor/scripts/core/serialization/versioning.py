"""Schema versioning and sequential migration registry."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Final

from scripts.core.errors import UnsupportedFileVersionError

__all__ = (
    "CURRENT_VERSION",
    "Migration",
    "migrate_to_current",
    "register_migration",
)

CURRENT_VERSION: Final[int] = 1

Migration = Callable[[dict[str, Any]], dict[str, Any]]

_MIGRATIONS: dict[int, Migration] = {}


def register_migration(from_version: int, fn: Migration) -> None:
    """Register a migration upgrading ``from_version`` to ``from_version + 1``."""
    _MIGRATIONS[from_version] = fn


def migrate_to_current(
    raw: dict[str, Any],
    *,
    current_version: int = CURRENT_VERSION,
) -> dict[str, Any]:
    """Upgrade a serialized document dict to ``current_version``."""
    version = raw.get("version", current_version)
    if not isinstance(version, int) or isinstance(version, bool):
        raise UnsupportedFileVersionError(-1, current_version)
    if version > current_version:
        raise UnsupportedFileVersionError(version, current_version)

    data = dict(raw)
    while version < current_version:
        step = _MIGRATIONS.get(version)
        if step is None:
            raise UnsupportedFileVersionError(version, current_version)
        data = step(data)
        version += 1
        data["version"] = version

    if current_version == 1:
        raw_nodes = data.get("nodes")
        if not isinstance(raw_nodes, list):
            data["nodes"] = []
        else:
            normalized_nodes: list[dict[str, Any]] = []
            for entry in raw_nodes:
                if not isinstance(entry, dict):
                    continue
                node_dict = dict(entry)
                if "components" in node_dict:
                    comps = node_dict.get("components")
                    if not isinstance(comps, list):
                        node_dict["components"] = []
                    else:
                        node_dict["components"] = [
                            dict(c) for c in comps if isinstance(c, dict)
                        ]
                normalized_nodes.append(node_dict)
            data["nodes"] = normalized_nodes
    return data
