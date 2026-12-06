"""Lazy facade for built-in components."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from plyunit.core.components.sprite import SpriteRenderer
    from plyunit.services.animations.components.animation_controller import (
        AnimationController,
    )
    from plyunit.services.audio.components.audio_source import AudioSource
    from plyunit.services.particles.components.particle_emitter import ParticleEmitter

__all__ = (
    "AnimationController",
    "AudioSource",
    "ParticleEmitter",
    "SpriteRenderer",
)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "AnimationController": (
            "plyunit.services.animations.components.animation_controller"
        ),
        "AudioSource": "plyunit.services.audio.components.audio_source",
        "ParticleEmitter": "plyunit.services.particles.components.particle_emitter",
        "SpriteRenderer": "plyunit.core.components.sprite",
    },
    global_dict=globals(),
    all_exports=__all__,
)
