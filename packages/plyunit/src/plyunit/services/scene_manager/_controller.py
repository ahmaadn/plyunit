"""Fade-based transition controller component for SceneManager."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from plyunit.core.units.scene_unit import SceneUnit

from ._types import TransitionKind

if TYPE_CHECKING:
    from .service import SceneManager


class SceneController:
    """Handle fade-based transition behavior for ``SceneManager``.

    This behavior separates visual timing (the fade) from the scene
    manager's stack operations, then executes the operation at the fade
    midpoint.
    """

    @dataclass
    class _QueuedTransition:
        """A transition queued by :class:`SceneController`."""

        kind: TransitionKind
        """The queued transition kind."""
        scene_factory: Callable[[], SceneUnit] | None = None
        """Factory for the target scene (for transitions that need one)."""

    def __init__(self, duration: float = 0.25) -> None:
        """Initialize the fade transition behavior.

        Args:
            duration: Fade out/in duration in seconds.
        """
        self._scene_manager: SceneManager | None = None
        self.duration = max(0.01, float(duration))
        self.alpha = 0.0
        self.state = "idle"
        self._pending: SceneController._QueuedTransition | None = None

    def bind(self, scene_manager: SceneManager) -> None:
        """Bind behavior to a scene manager.

        Args:
            scene_manager: Target scene manager.
        """
        self._scene_manager = scene_manager

    def unbind(self) -> None:
        """Unbind behavior from manager and reset internal transition state."""
        self._scene_manager = None
        self._pending = None
        self.state = "idle"
        self.alpha = 0.0

    @property
    def busy(self) -> bool:
        """Check whether behavior is processing a transition.

        Returns:
            bool: ``True`` if the state is not ``idle``.
        """
        return self.state != "idle"

    def request(
        self,
        kind: TransitionKind,
        scene_factory: Callable[[], SceneUnit] | None = None,
    ) -> bool:
        """Request a new transition.

        Args:
            kind: The requested transition kind.
            scene_factory: Factory that creates the new scene for
                transitions that require a target scene.

        Returns:
            bool: ``True`` if the request was accepted, ``False`` if the
            behavior is still busy.

        Raises:
            ValueError: If the transition requires a scene_factory but none
                was provided.
        """
        if self.busy:
            return False

        if (
            kind
            in (
                TransitionKind.PUSH,
                TransitionKind.CHANGE,
                TransitionKind.REPLACE_ALL,
            )
            and scene_factory is None
        ):
            raise ValueError(f"scene_factory is required for transition {kind.name}")

        self._pending = SceneController._QueuedTransition(kind, scene_factory)
        self.state = "fading_out"
        if self._scene_manager is not None:
            self._scene_manager._notify_transition_started(kind)
        return True

    def request_push(self, scene_factory: Callable[[], SceneUnit]) -> bool:
        """Shortcut for push transition request.

        Args:
            scene_factory: Factory that creates the target scene.

        Returns:
            bool: ``True`` if the request was accepted.
        """
        return self.request(TransitionKind.PUSH, scene_factory)

    def request_pop(self) -> bool:
        """Shortcut for pop transition request.

        Returns:
            bool: ``True`` if the request was accepted.
        """
        return self.request(TransitionKind.POP)

    def request_change(self, scene_factory: Callable[[], SceneUnit]) -> bool:
        """Shortcut for change transition request.

        Args:
            scene_factory: Factory that creates the replacement scene.

        Returns:
            bool: ``True`` if the request was accepted.
        """
        return self.request(TransitionKind.CHANGE, scene_factory)

    def request_replace_all(self, scene_factory: Callable[[], SceneUnit]) -> bool:
        """Shortcut for replace_all transition request.

        Args:
            scene_factory: Factory that creates the new root scene.

        Returns:
            bool: ``True`` if the request was accepted.
        """
        return self.request(TransitionKind.REPLACE_ALL, scene_factory)

    def _apply_to_manager(self, pending: _QueuedTransition) -> None:
        """Apply queued transition to bound scene manager.

        Args:
            pending: Pending transition to apply.
        """
        manager = self._scene_manager
        if manager is None:
            return

        scene = pending.scene_factory() if pending.scene_factory is not None else None

        match pending.kind:
            case TransitionKind.PUSH:
                if scene is None:
                    return
                manager.push(scene)
            case TransitionKind.POP:
                manager.pop()
            case TransitionKind.CHANGE:
                if scene is None:
                    return
                manager.change(scene)
            case TransitionKind.REPLACE_ALL:
                if scene is None:
                    return
                manager.replace_all(scene)

        manager._pending_midpoint = pending.kind

    def update(self, dt: float) -> None:
        """Update fade state and apply transition at midpoint.

        Args:
            dt: Delta time in seconds.
        """
        if self.state == "idle":
            self.alpha = 0.0
            return

        step = 255.0 * float(dt) / self.duration

        if self.state == "fading_out":
            self.alpha = min(255.0, self.alpha + step)
            if self.alpha >= 255.0 and self._pending is not None:
                pending = self._pending
                self._pending = None
                self._apply_to_manager(pending)
                self.state = "fading_in"
            return

        if self.state == "fading_in":
            self.alpha = max(0.0, self.alpha - step)
            if self.alpha <= 0.0:
                self.state = "idle"
                if self._scene_manager is not None:
                    self._scene_manager._notify_transition_finished(
                        self._scene_manager.current,
                    )
            return

        self.alpha = 0.0
