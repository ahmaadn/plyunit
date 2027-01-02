"""Shared asset URI, identity, registry, and .meta.json exceptions."""

from __future__ import annotations

__all__ = (
    "AssetError",
    "AssetNotFoundError",
    "DuplicateAssetError",
    "DuplicateUIDError",
    "InvalidAssetIDError",
    "InvalidAssetURIError",
    "MetaRegistryError",
)


class AssetError(Exception):
    """Base error for asset identity, loading, and registry failures."""


class InvalidAssetURIError(AssetError, ValueError):
    """Raised when an asset URI does not conform to vfs:// or uid:// grammar."""


class InvalidAssetIDError(AssetError, ValueError):
    """Raised when an asset_id violates canonical POSIX ID rules."""


class DuplicateAssetError(AssetError, ValueError):
    """Raised when an asset_id (or case-folded equivalent) already exists."""

    def __init__(
        self,
        domain: str,
        asset_id: str,
        *,
        existing_id: str | None = None,
        detail: str = "",
    ) -> None:
        self.domain = domain
        self.asset_id = asset_id
        self.existing_id = existing_id
        suffix = f": {detail}" if detail else ""
        if existing_id is not None and existing_id != asset_id:
            msg = (
                f"Case-conflicting asset_id '{asset_id}' conflicts with "
                f"'{existing_id}' in domain '{domain}'{suffix}"
            )
        else:
            msg = f"Duplicate asset_id '{asset_id}' in domain '{domain}'{suffix}"
        super().__init__(msg)


class DuplicateUIDError(AssetError, ValueError):
    """Raised when two .meta.json entries claim the same uid."""


class AssetNotFoundError(AssetError, FileNotFoundError):
    """Raised when a requested vfs:// path, uid://, or asset_id cannot be found."""


class MetaRegistryError(AssetError, ValueError):
    """Raised when .meta.json cannot be parsed, validated, or safely synced."""
