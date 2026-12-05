"""Audio schemas, playback identifiers, 2D spatial math, and Audio service."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from ._types import SoundBankConfig, SoundBankEntry, VoiceId
    from .service import Audio
    from .spatial import compute_spatial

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
        "SoundBankConfig": "plyunit.services.audio._types",
        "SoundBankEntry": "plyunit.services.audio._types",
        "VoiceId": "plyunit.services.audio._types",
        "compute_spatial": "plyunit.services.audio._types",
    },
    global_dict=globals(),
    all_exports=__all__,
)
