"""Lazy facade for the optional ImGui UI service.

Importing this package does not require ``imgui-bundle``, ``pyopengl``, or a
live graphics context; ``ImGui`` is resolved on first attribute access.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from ._types import DrawCallback
    from .service import ImGui

__all__ = ("DrawCallback", "ImGui")


__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "ImGui": "plyunit.services.imgui.service",
        "DrawCallback": "plyunit.services.imgui._types",
    },
    global_dict=globals(),
    all_exports=__all__,
)
