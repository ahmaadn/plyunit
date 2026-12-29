"""Lazy facade for the ``UserStorage`` service."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from ._paths import StorageArea
    from .exceptions import PathTraversalError, UserStorageError
    from .service import UserStorage

__all__ = (
    "PathTraversalError",
    "StorageArea",
    "UserStorage",
    "UserStorageError",
)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "PathTraversalError": "plyunit.services.user_storage.exceptions",
        "StorageArea": "plyunit.services.user_storage._paths",
        "UserStorage": "plyunit.services.user_storage.service",
        "UserStorageError": "plyunit.services.user_storage.exceptions",
    },
    global_dict=globals(),
    all_exports=__all__,
)
