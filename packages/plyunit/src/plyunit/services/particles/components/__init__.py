"""Particle service components."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from .particle_emitter import ParticleEmitter

__all__ = ("ParticleEmitter",)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "ParticleEmitter": "plyunit.services.particles.components.particle_emitter",
    },
    global_dict=globals(),
    all_exports=__all__,
)
