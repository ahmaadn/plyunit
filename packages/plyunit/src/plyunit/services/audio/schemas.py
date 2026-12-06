"""JSON sound-bank schemas for the audio service."""

from __future__ import annotations

from typing import Literal, TypedDict


class SoundBankEntry(TypedDict, total=False):
    """A single entry in ``SoundBankConfig.entries``."""

    id: str
    path: str
    kind: Literal["sound", "music"]
    volume: float
    loop: bool
    group: str


class SoundBankConfig(TypedDict, total=False):
    """JSON sound bank schema loaded by ``Audio.load_bank``."""

    id: str
    base_path: str
    entries: list[SoundBankEntry]
