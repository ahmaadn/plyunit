"""Audio service components."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from .audio_source import AudioSource

__all__ = ("AudioSource",)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "AudioSource": "plyunit.services.audio.components.audio_source",
    },
    global_dict=globals(),
    all_exports=__all__,
)
