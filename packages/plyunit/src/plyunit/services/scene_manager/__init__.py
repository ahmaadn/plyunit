"""Scene stack management service and transition types."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from ._controller import SceneController
    from ._models import SceneTransitionEvent
    from ._types import TransitionKind
    from .exceptions import SceneManagerError
    from .service import SceneManager

__all__ = (
    "SceneController",
    "SceneManager",
    "SceneManagerError",
    "SceneTransitionEvent",
    "TransitionKind",
)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "SceneManager": "plyunit.services.scene_manager.service",
        "SceneController": "plyunit.services.scene_manager._controller",
        "SceneTransitionEvent": "plyunit.services.scene_manager._models",
        "TransitionKind": "plyunit.services.scene_manager._types",
        "SceneManagerError": "plyunit.services.scene_manager.exceptions",
    },
    global_dict=globals(),
    all_exports=__all__,
)
