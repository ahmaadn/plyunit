"""Domain-specific exceptions for the assets service."""

from __future__ import annotations

from plyunit.utils.exceptions import (
    AssetError,
    AssetNotFoundError,
    DuplicateAssetError,
    DuplicateUIDError,
    InvalidAssetIDError,
    InvalidAssetURIError,
    MetaRegistryError,
)

__all__ = (
    "AssetError",
    "AssetNotFoundError",
    "AssetsError",
    "DuplicateAssetError",
    "DuplicateUIDError",
    "InvalidAssetIDError",
    "InvalidAssetURIError",
    "MetaRegistryError",
)


class AssetsError(AssetError):
    """Base exception for asset loading and packing errors."""
