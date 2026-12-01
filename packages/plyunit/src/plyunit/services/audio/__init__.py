"""Audio schemas, playback identifiers, 2D spatial math, and Audio service."""

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

from ._types import SoundBankConfig, SoundBankEntry, VoiceId
from .spatial import compute_spatial

if TYPE_CHECKING:
    from .service import Audio

__all__ = (
    "Audio",
    "SoundBankConfig",
    "SoundBankEntry",
    "VoiceId",
    "compute_spatial",
)


__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "Audio": "plyunit.services.audio.service",
    },
    global_dict=globals(),
    all_exports=__all__,
)
