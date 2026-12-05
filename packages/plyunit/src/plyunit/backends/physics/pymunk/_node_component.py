"""Shared base class for pymunk node-attached components (PhysicsBody, PhysicsArea)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from plyunit.core.components.component import Component

if TYPE_CHECKING:
    from plyunit.backends.ports.physics import IPhysics
    from plyunit.services.physics._types import PhysicsShape


class _PymunkNodeComponent(Component):
    """Common lifecycle, transform delegation, and shape syncing for pymunk."""

    shapes: list[PhysicsShape]
    _registered: bool
    _physics_service: IPhysics | None

    def _require_unit_label(self) -> str:
        return type(self).__name__

    def _sync_shapes(self, service: IPhysics) -> None:
        raise NotImplementedError

    def _register_with_physics(self, service: IPhysics) -> None:
        raise NotImplementedError

    def _unregister_from_physics(self, service: IPhysics) -> None:
        raise NotImplementedError

    @property
    def transform(self) -> Any:
        """Return the owning unit's transform.

        Raises:
            RuntimeError: If the component is not attached to a NodeUnit.
        """
        if self.unit is None:
            raise RuntimeError(
                f"{self._require_unit_label()} must be attached to a NodeUnit"
            )
        return self.unit.transform

    @property
    def parent(self) -> Any:
        """Return the owning unit's parent, or ``None`` when unattached."""
        return None if self.unit is None else self.unit.parent

    def world_transform_lerp(self, alpha: float | None = None) -> Any:
        """Return the owning unit's world transform, optionally interpolated.

        Args:
            alpha: Interpolation alpha; ``None`` uses the unit's default.

        Raises:
            RuntimeError: If the component is not attached to a NodeUnit.
        """
        if self.unit is None:
            raise RuntimeError(
                f"{self._require_unit_label()} must be attached to a NodeUnit"
            )
        return self.unit.world_transform_lerp(alpha)

    def remove_shape(self, shape: PhysicsShape) -> None:
        """Remove a collision shape and sync with Physics if registered."""
        if shape in self.shapes:
            self.shapes.remove(shape)
            if self._registered and self._physics_service is not None:
                self._sync_shapes(self._physics_service)

    def clear_shapes(self) -> None:
        """Remove all shapes and sync with Physics if registered."""
        self.shapes.clear()
        if self._registered and self._physics_service is not None:
            self._sync_shapes(self._physics_service)

    def on_start(self) -> None:
        """Recalculate the world transform and register with the Physics service."""
        if self.unit is None:
            return

        if self.transform.dirty:
            parent_world = self.parent.transform.world if self.parent else None
            self.transform.recalc_world(parent_world)
            self.transform.reset_interpolation()

        svc = cast("IPhysics", self.unit.one("@Physics", scope="global"))
        self._physics_service = svc
        self._register_with_physics(svc)

    def on_destroy(self) -> None:
        """Unregister from the Physics service."""
        if self._physics_service is not None:
            self._unregister_from_physics(self._physics_service)
            self._physics_service = None

    def destroy(self) -> None:
        """Destroy the component through its unit, or directly when unattached."""
        if self.unit is not None:
            self.unit.destroy_component(self)
        else:
            self.on_destroy()
