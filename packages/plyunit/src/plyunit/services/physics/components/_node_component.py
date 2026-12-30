"""Shared base class for node-attached physics components (PhysicsBody, PhysicsArea)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from plyunit.core.components.component import Component

if TYPE_CHECKING:
    from plyunit.services.physics._types import PhysicsHandle, PhysicsShape
    from plyunit.services.physics.service import Physics


class _PhysicsNodeComponent(Component):
    """Common lifecycle, transform delegation, and shape syncing for physics."""

    shapes: list[PhysicsShape]
    _registered: bool
    _physics_handle: PhysicsHandle | None
    _physics_service: Physics | None

    def __init__(self, name: str | None = None) -> None:
        self._enabled = True
        self._registered = False
        self._physics_service = None
        self._physics_handle = None
        super().__init__(name=name)

    @property
    def enabled(self) -> bool:
        """Whether this physics body or area is active in simulation and debug draw."""
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = value
        if (
            self._registered
            and self._physics_service is not None
            and self._physics_handle is not None
        ):
            self._physics_service.set_body_active(self._physics_handle, value)

    def _require_unit_label(self) -> str:
        return type(self).__name__

    def _sync_shapes(self, service: Physics) -> None:
        raise NotImplementedError

    def _register_with_physics(self, service: Physics) -> None:
        raise NotImplementedError

    def _unregister_from_physics(self, service: Physics) -> None:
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
        """Return the owning unit's world transform, optionally interpolated."""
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

        svc: Physics = self.unit.one("@Physics", scope="global")
        self._physics_service = svc
        self._register_with_physics(svc)
        if not self._enabled and self._physics_handle is not None:
            svc.set_body_active(self._physics_handle, False)

    def on_exit_tree(self) -> None:
        """Unbind slot and pause simulation while detached (keeps handle/joints)."""
        if self._registered and self._physics_service is not None:
            self._physics_service.pause_node_component(self)

    def on_enter_tree(self) -> None:
        """Rebind slot and resume simulation (re-resolving @Physics across scenes)."""
        if self.unit is None or not self._registered:
            return
        svc: Physics | None = self.unit.one_or_none("@Physics", scope="global")
        if svc is None:
            return
        if self._physics_service is not None and svc is not self._physics_service:
            # Moved across scenes with different Physics: re-register cleanly.
            self._unregister_from_physics(self._physics_service)
            self._physics_service = svc
            self._register_with_physics(self._physics_service)
            return
        self._physics_service = svc
        if self._enabled:
            self._physics_service.resume_node_component(self)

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
