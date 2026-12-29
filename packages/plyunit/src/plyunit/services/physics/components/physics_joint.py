"""``PhysicsJoint``: scene-tree component managing Rapier joint lifecycles."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from plyunit.core.components import Component
from plyunit.core.types import Vec2Type
from plyunit.services.physics._types import JointHandle
from plyunit.services.physics.exceptions import PhysicsValidationError

from .physics_body import PhysicsBody

if TYPE_CHECKING:
    from plyunit.core.units.node_unit import NodeUnit
    from plyunit.services.physics._types import PhysicsHandle
    from plyunit.services.physics.service import Physics

__all__ = ("JointKind", "PhysicsJoint")

type JointKind = Literal["pin", "distance"]


class PhysicsJoint(Component):
    """Automatically creates and cleans up a ``pin`` or ``distance`` joint."""

    updates = True

    def __init__(
        self,
        *,
        kind: JointKind,
        target: NodeUnit | PhysicsBody | PhysicsHandle,
        anchor_a: Vec2Type = (0.0, 0.0),
        anchor_b: Vec2Type = (0.0, 0.0),
        rest_length: float | None = None,
        stiffness: float = 1.0,
        damping: float = 0.0,
        name: str | None = None,
    ) -> None:
        if kind not in ("pin", "distance"):
            raise PhysicsValidationError(
                f"unsupported joint kind {kind!r}; expected 'pin' or 'distance'"
            )
        super().__init__(name=name)
        self.kind: JointKind = kind
        self.target: NodeUnit | PhysicsBody | PhysicsHandle = target
        self.anchor_a: Vec2Type = anchor_a
        self.anchor_b: Vec2Type = anchor_b
        self.rest_length: float | None = rest_length
        self.stiffness: float = stiffness
        self.damping: float = damping
        self._handle: JointHandle | None = None
        self._physics_service: Physics | None = None
        self._target_handle: PhysicsHandle | None = None
        self._pending_attach: bool = False

    def _resolve_target(self) -> PhysicsBody | PhysicsHandle:
        from plyunit.core.units.node_unit import NodeUnit

        if isinstance(self.target, NodeUnit):
            return self.target[PhysicsBody]
        return self.target

    def _body_handle_is_alive(self, handle: PhysicsHandle | None) -> bool:
        if handle is None or self._physics_service is None:
            return False
        body_handles = getattr(self._physics_service, "_body_handle_to_index", None)
        if body_handles is None:
            return True
        return handle in body_handles

    @property
    def handle(self) -> JointHandle | None:
        if self._handle is not None and not self._body_handle_is_alive(
            self._target_handle
        ):
            self._handle = None
            self._target_handle = None
        return self._handle

    @property
    def is_attached(self) -> bool:
        return self.handle is not None

    def _try_create(self, *, defer_if_unready: bool) -> JointHandle | None:
        body_a = self.unit[PhysicsBody]
        if (
            not body_a._registered or body_a._physics_handle is None
        ) and not body_a.is_started:
            body_a.on_start()
            body_a._started = True
        if body_a._physics_handle is None:
            if defer_if_unready:
                self._pending_attach = True
                return None
            raise PhysicsValidationError(
                "owner PhysicsBody must be registered before creating PhysicsJoint"
            )

        target_obj = self._resolve_target()
        if isinstance(target_obj, PhysicsBody):
            if (
                (not target_obj._registered or target_obj._physics_handle is None)
                and not target_obj.is_started
                and target_obj.unit is not None
            ):
                target_obj.on_start()
                target_obj._started = True
            if target_obj._physics_handle is None:
                if defer_if_unready:
                    self._pending_attach = True
                    return None
                raise PhysicsValidationError(
                    "target PhysicsBody must be registered before creating PhysicsJoint"
                )
            target_handle: PhysicsHandle = target_obj._physics_handle
        else:
            target_handle = target_obj

        physics: Physics = self.unit.one("@Physics", scope="global")
        if self._handle is not None:
            self.remove()

        if self.kind == "pin":
            jh = physics.add_pin_joint(
                body_a,
                target_handle,
                anchor_a=self.anchor_a,
                anchor_b=self.anchor_b,
            )
        else:
            jh = physics.add_distance_joint(
                body_a,
                target_handle,
                anchor_a=self.anchor_a,
                anchor_b=self.anchor_b,
                rest_length=self.rest_length,
                stiffness=self.stiffness,
                damping=self.damping,
            )

        self._physics_service = physics
        self._handle = jh
        self._target_handle = target_handle
        self._pending_attach = False
        return jh

    def on_start(self) -> None:
        self._try_create(defer_if_unready=True)

    def update(self, dt: float) -> None:
        _ = dt
        if self._pending_attach and self._handle is None:
            self._try_create(defer_if_unready=True)

    def on_enter_tree(self) -> None:
        if self.is_started and self._handle is None:
            self._try_create(defer_if_unready=True)

    def on_exit_tree(self) -> None:
        self.remove()

    def on_destroy(self) -> None:
        self.remove()

    def recreate(self) -> JointHandle:
        self.remove()
        jh = self._try_create(defer_if_unready=False)
        assert jh is not None
        return jh

    def remove(self) -> None:
        self._pending_attach = False
        jh = self._handle
        physics = self._physics_service
        self._handle = None
        self._target_handle = None
        if jh is not None and physics is not None:
            physics.remove_joint(jh)
