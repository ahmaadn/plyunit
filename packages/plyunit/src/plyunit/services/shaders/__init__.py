from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

from .uniform import uniform_components

if TYPE_CHECKING:
    from plyunit.handler import Shader

    from .service import Shaders

__all__ = ("Shader", "Shaders", "uniform_components")


__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "Shader": "plyunit.handler",
        "Shaders": "plyunit.services.shaders.service",
    },
    global_dict=globals(),
    all_exports=__all__,
)
