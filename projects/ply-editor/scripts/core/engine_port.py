"""Engine boundary protocols matching the real plyunit API surface.

All core code depends on these protocols rather than concrete engine types,
so core and services remain testable without a window or GPU context.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

__all__ = ("ServiceLocator",)


class ServiceLocator(Protocol):
    """Minimal query surface matching ``plyunit.Unit`` lookup methods."""

    def one(self, target: str) -> object: ...
    def one_or_none(self, target: str) -> object | None: ...
    def group(self, tag: str) -> Iterable[object]: ...
