"""PhysicsArea — sensor/trigger zone component.

A component that detects overlaps without a physical collision response.
Useful for trigger zones, damage zones, pickup areas, etc.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pymunk

from plyunit.events.signal import Signal
from plyunit.services.physics._types import CollisionFilter, PhysicsHandle, PhysicsShape

from ._node_component import _PymunkNodeComponent

if TYPE_CHECKING:
    from plyunit.backends.ports.physics import IPhysics

    from .physics_body import PhysicsBody


class PhysicsArea(_PymunkNodeComponent):
    """Sensor zone for overlap detection.

    Produces no physical collision response (does not push bodies).
    It only detects when other bodies/areas enter or leave this area.

    Automatically registers with Physics when it enters the scene tree.

    Args:
        name: Optional unit name.
    """

    def __init__(self, name: str | None = None) -> None:
        """Initialize an empty sensor area with default filters and signals."""
        super().__init__(name=name)

        # Collision shapes — all of them are set as sensors
        self.shapes: list[PhysicsShape] = []

        # Collision filter
        self.filter = CollisionFilter()

        # Monitoring flags
        self.monitoring: bool = True
        """Whether this area detects overlaps (emits signals)?"""

        self.monitorable: bool = True
        """Whether this area can be detected by other areas/bodies?"""

        # --- Signals ---
        self.on_body_entered = Signal("on_body_entered")
        """Emitted when a PhysicsBody enters the area. Args: (PhysicsBody,)"""

        self.on_body_exited = Signal("on_body_exited")
        """Emitted when a PhysicsBody exits the area. Args: (PhysicsBody,)"""

        self.on_area_entered = Signal("on_area_entered")
        """Emitted when another PhysicsArea enters the area. Args: (PhysicsArea,)"""

        self.on_area_exited = Signal("on_area_exited")
        """Emitted when another PhysicsArea exits the area. Args: (PhysicsArea,)"""

        # Tracking of current overlaps
        self._overlapping_bodies: set[PhysicsBody] = set()
        self._overlapping_areas: set[PhysicsArea] = set()

        # Internal pymunk references
        self._pm_body: pymunk.Body | None = None
        self._pm_shapes: list[pymunk.Shape] = []
        self._physics_service: IPhysics | None = None
        self._physics_handle: PhysicsHandle | None = None
        self._registered = False

    @classmethod
    def sensor(cls, name: str | None = None) -> PhysicsArea:
        """Create a sensor area (alias for the default constructor)."""
        return cls(name=name)

    @property
    def name(self) -> str:
        """Return the component name."""
        return self._name

    def _sync_shapes(self, service: IPhysics) -> None:
        service.sync_area_shapes(self)

    def _register_with_physics(self, service: IPhysics) -> None:
        service.register_area(self)

    def _unregister_from_physics(self, service: IPhysics) -> None:
        service.unregister_area(self)

    def add_shape(self, shape: PhysicsShape) -> PhysicsShape:
        """Add a collision shape to the area.

        The shape is automatically set as a sensor.

        Args:
            shape: Shape definition.

        Returns:
            The same shape (fluent).
        """
        shape.is_sensor = True  # Force sensor mode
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
        """Internal: a PhysicsBody entered the area."""
        if not self.monitoring:
            return
        if body not in self._overlapping_bodies:
            self._overlapping_bodies.add(body)
            self.on_body_entered.emit(body)

    def _on_body_exit(self, body: PhysicsBody) -> None:
        """Internal: a PhysicsBody exited the area."""
        if body in self._overlapping_bodies:
            self._overlapping_bodies.discard(body)
            self.on_body_exited.emit(body)

    def _on_area_enter(self, area: PhysicsArea) -> None:
        """Internal: another PhysicsArea entered the area."""
        if not self.monitoring:
            return
        if area is not self and area not in self._overlapping_areas:
            self._overlapping_areas.add(area)
            self.on_area_entered.emit(area)

    def _on_area_exit(self, area: PhysicsArea) -> None:
        """Internal: another PhysicsArea exited the area."""
        if area in self._overlapping_areas:
            self._overlapping_areas.discard(area)
            self.on_area_exited.emit(area)

    def on_destroy(self) -> None:
        """Unregister from the Physics service and clear overlap tracking."""
        super().on_destroy()
        self._overlapping_bodies.clear()
        self._overlapping_areas.clear()
