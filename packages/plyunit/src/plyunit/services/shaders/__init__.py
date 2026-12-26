"""Shader management service and uniform helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from plyunit.handler import Shader

    from ._uniform import uniform_components
    from .exceptions import ShaderError
    from .service import Shaders

__all__ = ("Shader", "ShaderError", "Shaders", "uniform_components")


__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "Shader": "plyunit.handler",
        "ShaderError": "plyunit.services.shaders.exceptions",
        "Shaders": "plyunit.services.shaders.service",
        "uniform_components": "plyunit.services.shaders._uniform",
    },
    global_dict=globals(),
    all_exports=__all__,
)
