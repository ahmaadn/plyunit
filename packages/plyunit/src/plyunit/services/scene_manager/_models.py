"""Dataclass models for the scene_manager service."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ._types import TransitionKind

if TYPE_CHECKING:
    from plyunit.core.units.scene_unit import SceneUnit


@dataclass
class _Pending:
    """A pending transition to be applied at the end of the frame."""

    kind: TransitionKind
    """The requested transition kind."""
    unit: SceneUnit | None = field(default=None)
    """Target scene (for transitions that need one)."""


@dataclass(slots=True)
class SceneTransitionEvent:
    """Event data emitted when a transition is applied.

    Attributes:
        kind: The transition kind that was just applied.
        previous: Active scene before the transition (``None`` if the stack was empty).
        current: Active scene after the transition (``None`` if the stack is empty).
        depth: Number of scenes on the stack after the transition.
    """

    kind: TransitionKind
    previous: SceneUnit | None
    current: SceneUnit | None
    depth: int


