"""Animation service components."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from .animation_controller import AnimationController

__all__ = ("AnimationController",)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "AnimationController": (
            "plyunit.services.animations.components.animation_controller"
        ),
    },
    global_dict=globals(),
    all_exports=__all__,
)
