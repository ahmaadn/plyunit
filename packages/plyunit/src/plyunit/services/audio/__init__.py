"""Audio schemas, components, playback identifiers, 2D spatial math,
and Audio service."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from ._spatial import compute_spatial
    from ._types import VoiceId
    from .components.audio_source import AudioSource
    from .exceptions import AudioError
    from .handles import Music, Sound
    from .schemas import SoundBankConfig, SoundBankEntry
    from .service import Audio

__all__ = (
    "Audio",
    "AudioError",
    "AudioSource",
    "Music",
    "Sound",
    "SoundBankConfig",
    "SoundBankEntry",
    "VoiceId",
    "compute_spatial",
)


__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "Audio": "plyunit.services.audio.service",
        "AudioError": "plyunit.services.audio.exceptions",
        "AudioSource": "plyunit.services.audio.components.audio_source",
        "Music": "plyunit.services.audio.handles",
        "Sound": "plyunit.services.audio.handles",
        "SoundBankConfig": "plyunit.services.audio.schemas",
        "SoundBankEntry": "plyunit.services.audio.schemas",
        "VoiceId": "plyunit.services.audio._types",
        "compute_spatial": "plyunit.services.audio._spatial",
    },
    global_dict=globals(),
    all_exports=__all__,
)
