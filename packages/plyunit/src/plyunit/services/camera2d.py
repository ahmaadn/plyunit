from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from plyunit.backends.integrations import Camera2D

__all__ = ("Camera2D",)


__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "Camera2D": "plyunit.backends.integrations",
    },
    global_dict=globals(),
    all_exports=__all__,
)
