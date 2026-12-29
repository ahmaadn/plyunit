"""Domain-specific exceptions for the audio service."""

from __future__ import annotations


class AudioError(Exception):
    """Base exception for audio playback and bank loading errors."""
