"""Portable voice identifiers for the audio service."""

from __future__ import annotations

from typing import NewType

VoiceId = NewType("VoiceId", int)
"""Opaque playback identifier, unique within one audio service's lifetime."""
