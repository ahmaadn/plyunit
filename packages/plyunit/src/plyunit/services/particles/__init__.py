"""Particle pool service, emitter component, flyweight views, effect recipes,
and tile colliders."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from ._models import SpriteSheetAnimation
    from ._particle_view import ParticleView
    from ._registry import particle_effect, register_particle
    from ._tilemap_collider import TileMapCollider
    from .components.particle_emitter import ParticleEmitter
    from .exceptions import ParticleError
    from .service import ParticlePool

__all__ = (
    "ParticleEmitter",
    "ParticleError",
    "ParticlePool",
    "ParticleView",
    "SpriteSheetAnimation",
    "TileMapCollider",
    "particle_effect",
    "register_particle",
)


__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "ParticleEmitter": "plyunit.services.particles.components.particle_emitter",
        "ParticleError": "plyunit.services.particles.exceptions",
        "ParticlePool": "plyunit.services.particles.service",
        "ParticleView": "plyunit.services.particles._particle_view",
        "SpriteSheetAnimation": "plyunit.services.particles._models",
        "TileMapCollider": "plyunit.services.particles._tilemap_collider",
        "particle_effect": "plyunit.services.particles._registry",
        "register_particle": "plyunit.services.particles._registry",
    },
    global_dict=globals(),
    all_exports=__all__,
)
