"""PhysicsArea — backend-agnostic sensor/trigger zone component."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit.events.signal import Signal
from plyunit.services.physics._types import CollisionFilter, PhysicsHandle, PhysicsShape

from ._node_component import _PhysicsNodeComponent

if TYPE_CHECKING:
    from plyunit.services.physics.service import Physics

    from .physics_body import PhysicsBody


class PhysicsArea(_PhysicsNodeComponent):
    """Sensor zone for overlap detection (backend-agnostic).

    Produces no physical collision response; detects when ``PhysicsBody`` or
    other ``PhysicsArea`` components enter or leave.
    """

    def __init__(self, name: str | None = None) -> None:
        """Initialize an empty sensor area with default filters and signals."""
        super().__init__(name=name)

        self.shapes: list[PhysicsShape] = []
        self.filter = CollisionFilter()

        self._monitoring: bool = True
        self.monitorable: bool = True

        self.on_body_entered = Signal("on_body_entered")
        self.on_body_exited = Signal("on_body_exited")
        self.on_area_entered = Signal("on_area_entered")
        self.on_area_exited = Signal("on_area_exited")

        self._overlapping_bodies: set[PhysicsBody] = set()
        self._overlapping_areas: set[PhysicsArea] = set()

        self._physics_service: Physics | None = None
        self._physics_handle: PhysicsHandle | None = None
        self._registered = False

    @property
    def monitoring(self) -> bool:
        """Whether this area actively tracks and emits enter signals."""
        return self._monitoring

    @monitoring.setter
    def monitoring(self, value: bool) -> None:
        new_val = bool(value)
        was = self._monitoring
        self._monitoring = new_val
        if (
            (not was)
            and new_val
            and self._registered
            and self._physics_service is not None
        ):
            self._physics_service._sync_area_monitoring(self)

    @property
    def name(self) -> str:
        """Return the component name."""
        return self._name

    def _sync_shapes(self, service: Physics) -> None:
        service.sync_area_shapes(self)

    def _register_with_physics(self, service: Physics) -> None:
        service.register_area(self)

    def _unregister_from_physics(self, service: Physics) -> None:
        service.unregister_area(self)

    def add_shape(self, shape: PhysicsShape) -> PhysicsShape:
        """Add a collision shape to the area (forced into sensor mode)."""
        shape.is_sensor = True
        self.shapes.append(shape)
        if self._registered and self._physics_service is not None:
            self._physics_service.sync_area_shapes(self)
        return shape

    def get_overlapping_bodies(self) -> list[PhysicsBody]:
        """Return the list of PhysicsBody currently overlapping this area."""
        return list(self._overlapping_bodies)

    def get_overlapping_areas(self) -> list[PhysicsArea]:
        """Return the list of other PhysicsArea currently overlapping this area."""
        return list(self._overlapping_areas)

    def has_overlapping_bodies(self) -> bool:
        """Check whether any PhysicsBody is overlapping."""
        return len(self._overlapping_bodies) > 0

    def has_overlapping_areas(self) -> bool:
        """Check whether any other PhysicsArea is overlapping."""
        return len(self._overlapping_areas) > 0

    def _on_body_enter(self, body: PhysicsBody) -> None:
        if not self.monitoring:
            return
        if body not in self._overlapping_bodies:
            self._overlapping_bodies.add(body)
            self.on_body_entered.emit(body)

    def _on_body_exit(self, body: PhysicsBody) -> None:
        if body in self._overlapping_bodies:
            self._overlapping_bodies.discard(body)
            self.on_body_exited.emit(body)

    def _on_area_enter(self, area: PhysicsArea) -> None:
        if not self.monitoring:
            return
        if area is not self and area not in self._overlapping_areas:
            self._overlapping_areas.add(area)
            self.on_area_entered.emit(area)

    def _on_area_exit(self, area: PhysicsArea) -> None:
        if area in self._overlapping_areas:
            self._overlapping_areas.discard(area)
            self.on_area_exited.emit(area)

    def on_destroy(self) -> None:
        """Unregister from the Physics service and clear overlap tracking."""
        super().on_destroy()
        self._overlapping_bodies.clear()
        self._overlapping_areas.clear()
