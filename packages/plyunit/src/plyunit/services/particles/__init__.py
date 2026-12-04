"""Particle pool service, flyweight views, effect recipes, and tile colliders."""

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from .service import (
        ParticlePool,
        ParticleView,
        TileMapCollider,
        particle_effect,
        register_particle,
    )

__all__ = (
    "ParticlePool",
    "ParticleView",
    "TileMapCollider",
    "particle_effect",
    "register_particle",
)


__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "ParticlePool": "plyunit.services.particles.service",
        "ParticleView": "plyunit.services.particles.service",
        "TileMapCollider": "plyunit.services.particles.service",
        "particle_effect": "plyunit.services.particles.service",
        "register_particle": "plyunit.services.particles.service",
    },
    global_dict=globals(),
    all_exports=__all__,
)
