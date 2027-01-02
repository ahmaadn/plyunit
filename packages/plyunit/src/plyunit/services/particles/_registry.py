"""Global registries and registration decorators for particle views and effects."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ._particle_view import ParticleView

PARTICLE_VIEW_CLASSES: dict[str, type[ParticleView]] = {}
PARTICLE_EFFECTS: dict[str, Callable[..., None]] = {}


def register_particle(
    name: str,
    *,
    replace: bool = False,
) -> Callable[[type[ParticleView]], type[ParticleView]]:
    """Register a :class:`ParticleView` subclass in the global behavior registry."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Particle behavior name must be a non-empty string")

    def decorator(cls: type[ParticleView]) -> type[ParticleView]:
        from plyunit.utils.exceptions import DuplicateAssetError

        from ._particle_view import ParticleView

        if not isinstance(cls, type) or not issubclass(cls, ParticleView):
            raise TypeError(
                f"Particle behavior {name!r} must inherit from ParticleView"
            )
        if name in PARTICLE_VIEW_CLASSES and not replace:
            raise DuplicateAssetError("particle_behavior", name)
        PARTICLE_VIEW_CLASSES[name] = cls
        return cls

    return decorator


def particle_effect(
    name: str,
    *,
    replace: bool = False,
) -> Callable[[Callable[..., None]], Callable[..., None]]:
    """Register a composite particle effect recipe in the global registry."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Particle effect name must be a non-empty string")

    def decorator(func: Callable[..., None]) -> Callable[..., None]:
        from plyunit.utils.exceptions import DuplicateAssetError

        if not callable(func):
            raise TypeError(f"Particle effect {name!r} must be callable")
        if name in PARTICLE_EFFECTS and not replace:
            raise DuplicateAssetError("particle_effect", name)
        PARTICLE_EFFECTS[name] = func
        return func

    return decorator
