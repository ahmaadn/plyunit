"""Structural typing interfaces for units: ``IUnit`` and ``IServiceUnit``.

.. important::

    This module exists **only for static typing and for physics service adapters**.
    It declares *what* a unit looks like (attributes and method signatures),
    not *how* it behaves.

    The real implementations live in their own modules and remain the single
    source of truth for all behavior:

    - ``Unit``        → ``plyunit/core/units/unit.py``
    - ``ServiceUnit`` → ``plyunit/core/units/service_unit.py``
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol, overload, runtime_checkable

if TYPE_CHECKING:
    from plyunit.core.units.unit import QueryScope, Unit, UnitKind
    from plyunit.core.units.unit_registry import UnitRegistry


@runtime_checkable
class IUnit(Protocol):
    """Typing contract for the common ancestor of every unit."""

    name: str
    tags: set[str]
    singleton_kind: UnitKind
    global_units: UnitRegistry
    units: UnitRegistry | None

    @property
    def is_unique(self) -> bool:
        """Whether this unit is marked as unique (indexed under unique_name)."""
        ...

    @property
    def is_singleton(self) -> bool:
        """Whether this unit is a singleton (``scene`` or ``service``)."""
        ...

    @property
    def can_unregister_from_global(self) -> bool:
        """Whether this unit may be unregistered from the global registry."""
        ...

    def destroy(self) -> None:
        """Destroy this unit and unregister it from its registry."""
        ...

    def _membership_registry(self) -> UnitRegistry | None:
        """Registry where this unit should be registered."""
        ...

    def _scene_registry(self) -> UnitRegistry | None:
        """Scene registry for ``scope="scene"`` queries."""
        ...

    def add_tag(self, tag: str) -> None:
        """Add a tag to this unit."""
        ...

    def has_tag(self, tag: str) -> bool:
        """Whether this unit has the given tag."""
        ...

    def set_tags(self, tags: set[str] | None = None) -> None:
        """Replace the existing tags."""
        ...

    def remove_tag(self, tag: str) -> None:
        """Remove a tag (ignored if absent)."""
        ...

    @overload
    def group[T: Unit](
        self, unit_ref: type[T], *, scope: QueryScope = "mixed"
    ) -> list[T]: ...
    @overload
    def group(self, unit_ref: str, *, scope: QueryScope = "mixed") -> list[Unit]: ...
    def group(self, unit_ref: Any, *, scope: QueryScope = "mixed") -> Any:
        """Query all units matching a class or name reference."""
        ...

    def find_by_name(self, name: str, *, scope: QueryScope = "mixed") -> list[Unit]:
        """Find units by name with scope resolution."""
        ...

    def find_by_tag(self, tag: str, *, scope: QueryScope = "mixed") -> list[Unit]:
        """Find units by tag with scope resolution."""
        ...

    def find_unique_name(self, name: str, *, scope: QueryScope = "mixed") -> list[Unit]:
        """Find units registered under a unique name."""
        ...

    @overload
    def one[T](self, unit_ref: type[T], *, scope: QueryScope = "mixed") -> T: ...
    @overload
    def one(self, unit_ref: str, *, scope: QueryScope = "mixed") -> Any: ...
    def one(self, unit_ref: Any, *, scope: QueryScope = "mixed") -> Any:
        """Query exactly one matching unit."""
        ...

    @overload
    def one_or_none[T](
        self, unit_ref: type[T], *, scope: QueryScope = "mixed"
    ) -> T | None: ...
    @overload
    def one_or_none(self, unit_ref: str, *, scope: QueryScope = "mixed") -> Any: ...
    def one_or_none(self, unit_ref: Any, *, scope: QueryScope = "mixed") -> Any:
        """Query one matching unit, or ``None``."""
        ...


@runtime_checkable
class IServiceUnit(IUnit, Protocol):
    """Typing contract for global singleton services attached to an App."""

    def on_attach(self, app: Any) -> None:
        """Called when the service finishes creation with an active App."""
        ...

    def on_detach(self, app: Any) -> None:
        """Called when the service is removed from the active App."""
        ...

    def _attach_to_app(self, app: Any) -> None:
        """Attach to ``app`` via :meth:`on_attach`."""
        ...

    def _detach_from_app(self, app: Any) -> None:
        """Detach from ``app`` via :meth:`on_detach`."""
        ...

    def _finish_service_init(self) -> None:
        """Finalize service initialization once construction completes."""
        ...
