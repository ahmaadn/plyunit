"""Lazy facade for built-in components."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from plyunit.core.components.sprite import SpriteRenderer
    from plyunit.services.animations.components import AnimationController
    from plyunit.services.audio.components import AudioSource
    from plyunit.services.particles.components import ParticleEmitter
    from plyunit.services.physics import PhysicsArea, PhysicsBody, PhysicsDebugDraw

__all__ = (
    "AnimationController",
    "AudioSource",
    "ParticleEmitter",
    "PhysicsArea",
    "PhysicsBody",
    "PhysicsDebugDraw",
    "SpriteRenderer",
)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "AnimationController": "plyunit.services.animations.components",
        "AudioSource": "plyunit.services.audio.components",
        "ParticleEmitter": "plyunit.services.particles.components",
        "SpriteRenderer": "plyunit.core.components.sprite",
        "PhysicsBody": "plyunit.services.physics.components",
        "PhysicsArea": "plyunit.services.physics.components",
        "PhysicsDebugDraw": "plyunit.services.physics.components",
    },
    global_dict=globals(),
    all_exports=__all__,
)
