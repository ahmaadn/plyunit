"""Animation models, components, exceptions, and Animations service."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from ._models import AnimationClip, AnimationFrame
    from .components.animation_controller import AnimationController
    from .exceptions import AnimationError, AnimationValidationError
    from .service import Animations

__all__ = (
    "AnimationClip",
    "AnimationController",
    "AnimationError",
    "AnimationFrame",
    "AnimationValidationError",
    "Animations",
)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "Animations": "plyunit.services.animations.service",
        "AnimationController": (
            "plyunit.services.animations.components.animation_controller"
        ),
        "AnimationClip": "plyunit.services.animations._models",
        "AnimationFrame": "plyunit.services.animations._models",
        "AnimationError": "plyunit.services.animations.exceptions",
        "AnimationValidationError": "plyunit.services.animations.exceptions",
    },
    global_dict=globals(),
    all_exports=__all__,
)
